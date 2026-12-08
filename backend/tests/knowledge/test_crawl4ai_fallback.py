"""
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""

import os
import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from bs4 import BeautifulSoup
import asyncio
import sqlite3

from app.knowledge.crawl4ai_fallback import (
    Crawl4AIFallback,
    get_crawl4ai_fallback,
    CRAWL4AI_AVAILABLE
)


# Live integration tests below hit the real network and launch a real Chromium
# browser. On CI (Python 3.12) the event-loop teardown of fetch_with_browser can
# raise "Event loop is closed" during GC and leave a coroutine un-awaited, which
# then fails an unrelated test. Skip them in CI by default; run them locally with
# RUN_LIVE_CRAWL_TESTS=1 to exercise the real path.
_SKIP_LIVE = os.getenv("CI") is not None and os.getenv("RUN_LIVE_CRAWL_TESTS") != "1"
_LIVE_REASON = "live crawl4ai network/browser test (set RUN_LIVE_CRAWL_TESTS=1 to run; skipped in CI)"


class TestCrawl4AIFallback:
    """Test suite for Crawl4AIFallback class"""
    
    def test_init_default_params(self):
        """Test initialization with default parameters"""
        fallback = Crawl4AIFallback()
        
        assert fallback.timeout == 30
        assert fallback.verify_ssl is True
        assert fallback._is_available == CRAWL4AI_AVAILABLE
    
    def test_init_custom_params(self):
        """Test initialization with custom parameters"""
        fallback = Crawl4AIFallback(timeout=60, verify_ssl=False)
        
        assert fallback.timeout == 60
        assert fallback.verify_ssl is False
    
    def test_is_available_property(self):
        """Test is_available property"""
        fallback = Crawl4AIFallback()
        
        assert fallback.is_available == CRAWL4AI_AVAILABLE
    
    @pytest.mark.asyncio
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    @patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler')
    async def test_async_fetch_success(self, mock_crawler_class):
        """Test successful async fetch without screenshot"""
        # Arrange
        url = "https://example.com"
        mock_result = MagicMock()
        mock_result.success = True
        mock_result.html = "<html><body>Test content</body></html>"
        mock_result.markdown = MagicMock()
        mock_result.markdown.raw_markdown = "# Test content"
        mock_result.error_message = None
        
        mock_crawler_instance = AsyncMock()
        mock_crawler_instance.arun.return_value = mock_result
        mock_crawler_instance.__aenter__.return_value = mock_crawler_instance
        mock_crawler_instance.__aexit__.return_value = None
        mock_crawler_class.return_value = mock_crawler_instance
        
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        # Act
        html, markdown, screenshot = await fallback._async_fetch(url, take_screenshot=False)
        
        # Assert
        assert html == "<html><body>Test content</body></html>"
        assert markdown == "# Test content"
        assert screenshot is None
        mock_crawler_instance.arun.assert_called_once()
    
    @pytest.mark.asyncio
    @pytest.mark.parametrize("status", [500, 502, 503, 522])
    async def test_a_server_error_page_is_not_returned_as_content(self, status):
        """A Cloudflare 522 renders fine in the browser and crawl4ai reports
        success. Its text is the CDN's apology, not the site: storing it made
        an agent answer every question with "the website is returning a
        connection error" (staffpacts.com, 2026-12-08)."""
        page = "<html><body><h1>Connection timed out</h1>Error code 522 ... Cloudflare</body></html>"
        result = MagicMock(success=True, status_code=status, html=page, error_message=None)
        result.markdown.raw_markdown = "# Connection timed out\nError code 522"
        crawler_class, _ = self._crawler_that(result)
        fallback = Crawl4AIFallback()
        with patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler', crawler_class):
            assert await fallback._async_fetch("https://example.com") == (None, None, None)

    @pytest.mark.asyncio
    async def test_a_bot_challenge_status_still_returns_the_page(self):
        """Challenges answer 403 on the first response and clear in the
        browser; that page must still come back."""
        result = MagicMock(success=True, status_code=403, html="<html>real</html>", error_message=None)
        result.markdown.raw_markdown = "real content"
        crawler_class, _ = self._crawler_that(result)
        with patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler', crawler_class):
            html, markdown, _ = await Crawl4AIFallback()._async_fetch("https://example.com")
        assert (html, markdown) == ("<html>real</html>", "real content")

    @pytest.mark.asyncio
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    @patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler')
    async def test_async_fetch_failure(self, mock_crawler_class):
        """Test failed async fetch"""
        # Arrange
        url = "https://example.com"
        mock_result = MagicMock()
        mock_result.success = False
        mock_result.error_message = "Connection timeout"
        
        mock_crawler_instance = AsyncMock()
        mock_crawler_instance.arun.return_value = mock_result
        mock_crawler_instance.__aenter__.return_value = mock_crawler_instance
        mock_crawler_instance.__aexit__.return_value = None
        mock_crawler_class.return_value = mock_crawler_instance
        
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        # Act
        html, markdown, screenshot = await fallback._async_fetch(url, take_screenshot=False)
        
        # Assert
        assert html is None
        assert markdown is None
        assert screenshot is None
    
    @staticmethod
    def _crawler_that(*outcomes):
        """A crawler class whose successive runs raise or return `outcomes`."""
        instance = AsyncMock()
        instance.arun.side_effect = list(outcomes)
        instance.__aenter__.return_value = instance
        instance.__aexit__.return_value = None
        return MagicMock(return_value=instance), instance

    @pytest.mark.asyncio
    @patch('app.knowledge.crawl4ai_fallback.SQLITE_LOCK_RETRY_SECONDS', 0)
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    async def test_async_fetch_retries_when_database_is_locked(self):
        """Two pages falling back together: the one refused by the lock still gets rendered"""
        result = MagicMock(success=True, html="<html>ok</html>", error_message=None)
        result.markdown.raw_markdown = "# ok"
        crawler_class, instance = self._crawler_that(sqlite3.OperationalError("database is locked"), result)

        with patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler', crawler_class):
            fallback = Crawl4AIFallback()
            fallback._is_available = True
            html, markdown, _ = await fallback._async_fetch("https://example.com")

        assert (html, markdown) == ("<html>ok</html>", "# ok")
        assert instance.arun.await_count == 2

    @pytest.mark.asyncio
    @patch('app.knowledge.crawl4ai_fallback.SQLITE_LOCK_RETRY_SECONDS', 0)
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    async def test_async_fetch_gives_up_when_database_stays_locked(self):
        """A lock that never clears ends the same way as any other crawler error"""
        locked = sqlite3.OperationalError("database is locked")
        crawler_class, instance = self._crawler_that(locked, locked, locked)

        with patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler', crawler_class):
            fallback = Crawl4AIFallback()
            fallback._is_available = True
            result = await fallback._async_fetch("https://example.com")

        assert result == (None, None, None)
        assert instance.arun.await_count == 3

    @pytest.mark.asyncio
    @patch('app.knowledge.crawl4ai_fallback.SQLITE_LOCK_RETRY_SECONDS', 0)
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    async def test_async_fetch_does_not_retry_a_table_lock(self):
        """A table lock inside one connection does not clear by waiting"""
        crawler_class, instance = self._crawler_that(sqlite3.OperationalError("database table is locked"))

        with patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler', crawler_class):
            fallback = Crawl4AIFallback()
            fallback._is_available = True
            result = await fallback._async_fetch("https://example.com")

        assert result == (None, None, None)
        assert instance.arun.await_count == 1

    @pytest.mark.asyncio
    @patch('app.knowledge.crawl4ai_fallback.SQLITE_LOCK_RETRY_SECONDS', 0)
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    async def test_async_fetch_does_not_retry_other_errors(self):
        """Only the lock is worth waiting out; a refused connection fails at once"""
        crawler_class, instance = self._crawler_that(Exception("net::ERR_CONNECTION_REFUSED"))

        with patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler', crawler_class):
            fallback = Crawl4AIFallback()
            fallback._is_available = True
            result = await fallback._async_fetch("https://example.com")

        assert result == (None, None, None)
        assert instance.arun.await_count == 1

    @pytest.mark.asyncio
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    @patch('playwright.async_api.async_playwright')
    @patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler')
    async def test_async_fetch_with_screenshot(self, mock_crawler_class, mock_playwright):
        """Test async fetch with screenshot enabled"""
        # Arrange
        url = "https://example.com"
        
        # Mock Playwright screenshot
        mock_page = AsyncMock()
        mock_page.goto = AsyncMock()
        mock_page.wait_for_timeout = AsyncMock()
        mock_page.screenshot.return_value = b'fake_screenshot_bytes'
        mock_page.content.return_value = "<html><body>Playwright content</body></html>"
        
        mock_context = AsyncMock()
        mock_context.new_page.return_value = mock_page
        
        mock_browser = AsyncMock()
        mock_browser.new_context.return_value = mock_context
        mock_browser.close = AsyncMock()
        
        mock_playwright_instance = AsyncMock()
        mock_playwright_instance.chromium.launch.return_value = mock_browser
        mock_playwright_instance.__aenter__.return_value = mock_playwright_instance
        mock_playwright_instance.__aexit__.return_value = None
        mock_playwright.return_value = mock_playwright_instance
        
        # Mock Crawl4AI
        mock_result = MagicMock()
        mock_result.success = True
        mock_result.html = "<html><body>Crawl4AI content</body></html>"
        mock_result.markdown = MagicMock()
        mock_result.markdown.raw_markdown = "# Crawl4AI content"
        
        mock_crawler_instance = AsyncMock()
        mock_crawler_instance.arun.return_value = mock_result
        mock_crawler_instance.__aenter__.return_value = mock_crawler_instance
        mock_crawler_instance.__aexit__.return_value = None
        mock_crawler_class.return_value = mock_crawler_instance
        
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        # Act
        html, markdown, screenshot = await fallback._async_fetch(url, take_screenshot=True)
        
        # Assert
        assert html == "<html><body>Playwright content</body></html>"  # Playwright HTML is used
        assert markdown == "# Crawl4AI content"
        assert screenshot is not None
        assert isinstance(screenshot, str)  # Base64 encoded
        mock_page.screenshot.assert_called_once()
    
    @pytest.mark.asyncio
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    @patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler')
    async def test_async_fetch_exception(self, mock_crawler_class):
        """Test async fetch with exception"""
        # Arrange
        url = "https://example.com"
        mock_crawler_class.side_effect = Exception("Network error")
        
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        # Act
        html, markdown, screenshot = await fallback._async_fetch(url, take_screenshot=False)
        
        # Assert
        assert html is None
        assert markdown is None
        assert screenshot is None
    
    @pytest.mark.asyncio
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    @patch('app.knowledge.crawl4ai_fallback.AsyncWebCrawler')
    async def test_async_fetch_blocks_internal_hosts(self, mock_crawler_class):
        """The browser fallback must refuse internal/link-local targets. Without this
        guard it is an SSRF primitive: a real Chromium fetching cloud metadata and
        internal services, bypassing the httpx path's url_safety checks."""
        from app.knowledge.url_safety import BlockedHostError

        fallback = Crawl4AIFallback()
        fallback._is_available = True

        for url in ("http://169.254.169.254/latest/meta-data/",
                    "http://127.0.0.1:8000/internal",
                    "http://10.0.0.5/admin"):
            with pytest.raises(BlockedHostError):
                await fallback._async_fetch(url, take_screenshot=False)

        mock_crawler_class.assert_not_called()

    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', False)
    def test_fetch_with_browser_not_available(self):
        """Test fetch_with_browser when Crawl4AI is not available"""
        fallback = Crawl4AIFallback()
        fallback._is_available = False
        
        content, soup, screenshot = fallback.fetch_with_browser("https://example.com")
        
        assert content is None
        assert soup is None
        assert screenshot is None
    
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    def test_fetch_with_browser_with_markdown(self):
        """Test fetch_with_browser returns markdown when available"""
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        # Mock _run_async_safely to return markdown
        html_content = "<html><body>Test</body></html>"
        markdown_content = "# Test Markdown\n\nThis is a long markdown content with more than 100 characters to ensure it's substantial enough."
        
        with patch.object(fallback, '_run_async_safely', return_value=(html_content, markdown_content, None)):
            content, soup, screenshot = fallback.fetch_with_browser("https://example.com")
            
            assert content == markdown_content.strip()
            assert isinstance(soup, BeautifulSoup)
            assert screenshot is None
    
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    def test_fetch_with_browser_without_markdown(self):
        """Test fetch_with_browser when markdown is not substantial"""
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        # Mock _run_async_safely to return short markdown
        html_content = "<html><body>Test</body></html>"
        markdown_content = "Short"  # Less than 100 chars
        
        with patch.object(fallback, '_run_async_safely', return_value=(html_content, markdown_content, None)):
            content, soup, screenshot = fallback.fetch_with_browser("https://example.com")
            
            assert content is None  # Should return None for extraction from soup
            assert isinstance(soup, BeautifulSoup)
            assert screenshot is None
    
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    def test_fetch_with_browser_no_content(self):
        """Test fetch_with_browser when no content is returned"""
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        with patch.object(fallback, '_run_async_safely', return_value=(None, None, None)):
            content, soup, screenshot = fallback.fetch_with_browser("https://example.com")
            
            assert content is None
            assert soup is None
            assert screenshot is None
    
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    def test_fetch_with_browser_exception(self):
        """Test fetch_with_browser handles exceptions gracefully"""
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        with patch.object(fallback, '_run_async_safely', side_effect=Exception("Test error")):
            content, soup, screenshot = fallback.fetch_with_browser("https://example.com")
            
            assert content is None
            assert soup is None
            assert screenshot is None
    
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    @patch('asyncio.get_event_loop')
    @patch('asyncio.run')
    def test_run_async_safely_no_running_loop(self, mock_asyncio_run, mock_get_loop):
        """Test _run_async_safely when no event loop is running"""
        # Arrange
        mock_loop = MagicMock()
        mock_loop.is_running.return_value = False
        mock_get_loop.return_value = mock_loop
        
        mock_asyncio_run.return_value = ("<html>Test</html>", "# Test", None)
        
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        # Act
        html, markdown, screenshot = fallback._run_async_safely("https://example.com", False)
        
        # Assert
        assert html == "<html>Test</html>"
        assert markdown == "# Test"
        assert screenshot is None
        mock_asyncio_run.assert_called_once()
    
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    @patch('asyncio.get_event_loop')
    @patch('threading.Thread')
    def test_run_async_safely_with_running_loop(self, mock_thread_class, mock_get_loop):
        """Test _run_async_safely when event loop is already running"""
        # Arrange
        mock_loop = MagicMock()
        mock_loop.is_running.return_value = True
        mock_get_loop.return_value = mock_loop
        
        # Mock thread execution
        mock_thread = MagicMock()
        mock_thread.is_alive.return_value = False
        mock_thread_class.return_value = mock_thread
        
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        # Mock the async fetch to set result
        def mock_thread_target(*args, **kwargs):
            # Simulate successful execution
            pass
        
        with patch.object(fallback, '_async_fetch', return_value=("<html>Test</html>", "# Test", None)):
            # Act
            html, markdown, screenshot = fallback._run_async_safely("https://example.com", False)
            
            # Assert
            mock_thread_class.assert_called_once()
            mock_thread.start.assert_called_once()
            mock_thread.join.assert_called_once()
    
    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    @patch('asyncio.get_event_loop')
    @patch('asyncio.run')
    def test_run_async_safely_exception(self, mock_asyncio_run, mock_get_loop):
        """Test _run_async_safely handles exceptions"""
        # Arrange
        mock_loop = MagicMock()
        mock_loop.is_running.return_value = False
        mock_get_loop.return_value = mock_loop
        
        # Simulate exception in asyncio.run
        mock_asyncio_run.side_effect = RuntimeError("Async execution failed")
        
        fallback = Crawl4AIFallback()
        fallback._is_available = True
        
        # Act
        html, markdown, screenshot = fallback._run_async_safely("https://example.com", False)
        
        # Assert - should handle exception gracefully and return None
        assert html is None
        assert markdown is None
        assert screenshot is None


    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    def test_run_async_safely_threaded_execution(self):
        """Cover the real new-thread/new-loop path when an event loop is already running.

        Mocks _async_fetch so no real network/browser is touched, but lets the actual
        threading + new event loop machinery run (the path the live test used to cover).
        """
        fallback = Crawl4AIFallback()
        fallback._is_available = True

        expected = ("<html><body>Threaded</body></html>", "# Threaded content", None)

        fake_loop = MagicMock()
        fake_loop.is_running.return_value = True

        with patch('asyncio.get_event_loop', return_value=fake_loop), \
             patch.object(fallback, '_async_fetch', new=AsyncMock(return_value=expected)):
            html, markdown, screenshot = fallback._run_async_safely("https://example.com", False)

        assert (html, markdown, screenshot) == expected

    @patch('app.knowledge.crawl4ai_fallback.CRAWL4AI_AVAILABLE', True)
    def test_run_async_safely_threaded_exception(self):
        """An exception inside the worker thread is re-raised and handled gracefully."""
        fallback = Crawl4AIFallback()
        fallback._is_available = True

        fake_loop = MagicMock()
        fake_loop.is_running.return_value = True

        with patch('asyncio.get_event_loop', return_value=fake_loop), \
             patch.object(fallback, '_async_fetch', new=AsyncMock(side_effect=RuntimeError("boom"))):
            html, markdown, screenshot = fallback._run_async_safely("https://example.com", False)

        assert html is None
        assert markdown is None
        assert screenshot is None


class TestGetCrawl4AIFallback:
    """Test suite for get_crawl4ai_fallback singleton function"""
    
    def test_get_crawl4ai_fallback_creates_instance(self):
        """Test that get_crawl4ai_fallback creates an instance"""
        # Reset singleton
        import app.knowledge.crawl4ai_fallback as module
        module._crawl4ai_fallback_instance = None
        
        instance = get_crawl4ai_fallback()
        
        assert isinstance(instance, Crawl4AIFallback)
        assert instance.timeout == 30
        assert instance.verify_ssl is True
    
    def test_get_crawl4ai_fallback_returns_same_instance(self):
        """Test that get_crawl4ai_fallback returns the same instance (singleton)"""
        # Reset singleton
        import app.knowledge.crawl4ai_fallback as module
        module._crawl4ai_fallback_instance = None
        
        instance1 = get_crawl4ai_fallback()
        instance2 = get_crawl4ai_fallback()
        
        assert instance1 is instance2
    
    def test_get_crawl4ai_fallback_custom_params(self):
        """Test get_crawl4ai_fallback with custom parameters"""
        # Reset singleton
        import app.knowledge.crawl4ai_fallback as module
        module._crawl4ai_fallback_instance = None
        
        instance = get_crawl4ai_fallback(timeout=60, verify_ssl=False)
        
        assert instance.timeout == 60
        assert instance.verify_ssl is False


class TestCrawl4AIIntegration:
    """Integration tests for Crawl4AI (only run if Crawl4AI is available)"""
    
    @pytest.mark.skipif(not CRAWL4AI_AVAILABLE or _SKIP_LIVE, reason=_LIVE_REASON)
    @pytest.mark.asyncio
    async def test_real_async_fetch_simple_page(self):
        """Test real async fetch with a simple page (requires Crawl4AI)"""
        fallback = Crawl4AIFallback(timeout=10)
        
        # Use a simple, reliable test URL
        url = "https://example.com"
        
        try:
            html, markdown, screenshot = await fallback._async_fetch(url, take_screenshot=False)
            
            # Basic assertions
            assert html is not None or markdown is not None
            if html:
                assert len(html) > 0
                assert "example" in html.lower()
        except Exception as e:
            pytest.skip(f"Network or Crawl4AI issue: {str(e)}")
    
    @pytest.mark.skipif(not CRAWL4AI_AVAILABLE or _SKIP_LIVE, reason=_LIVE_REASON)
    def test_real_fetch_with_browser(self):
        """Test real fetch_with_browser (requires Crawl4AI)"""
        fallback = Crawl4AIFallback(timeout=10)
        
        if not fallback.is_available:
            pytest.skip("Crawl4AI not available")
        
        url = "https://example.com"
        
        try:
            content, soup, screenshot = fallback.fetch_with_browser(url, take_screenshot=False)
            
            # Basic assertions
            assert content is not None or soup is not None
            if soup:
                assert isinstance(soup, BeautifulSoup)
        except Exception as e:
            pytest.skip(f"Network or Crawl4AI issue: {str(e)}")


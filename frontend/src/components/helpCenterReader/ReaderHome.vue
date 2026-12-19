<!--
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
*/
-->
<script setup lang="ts">
import { computed, onMounted } from 'vue'
import type { ReaderTopic } from '@/types/helpCenterReader'
import { READER_SEARCH_MAX_CHARS, useHelpCenterReader } from '@/composables/useHelpCenterReader'
import ReaderArticleList from './ReaderArticleList.vue'
import ReaderAsk from './ReaderAsk.vue'

// Named for the page's KeepAlive
defineOptions({ name: 'ReaderHome' })

// A single topic needs no list of topics to jump between
const MIN_TOPICS_FOR_NAV = 2

const { home, search, loading, error, load } = useHelpCenterReader()

const topics = computed(() => home.value?.topics ?? [])
const showTopicNav = computed(() => topics.value.length >= MIN_TOPICS_FOR_NAV)

const topicId = (index: number) => `reader-topic-${index}`
const articleCount = (topic: ReaderTopic) =>
  topic.articles.length === 1 ? '1 article' : `${topic.articles.length} articles`

function reducedMotion(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

function jumpTo(index: number) {
  document.getElementById(topicId(index))?.scrollIntoView({
    block: 'start',
    behavior: reducedMotion() ? 'auto' : 'smooth',
  })
}

onMounted(load)
</script>

<template>
  <div class="reader-home">
    <div class="reader-home__tools">
      <label class="search">
        <svg class="search__icon" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
        <input
          v-model="search"
          class="search__input"
          type="search"
          :maxlength="READER_SEARCH_MAX_CHARS"
          placeholder="Search articles"
          aria-label="Search help center articles"
        />
      </label>
      <ReaderAsk v-if="home?.can_ask" />
    </div>

    <p v-if="error" class="reader-home__note reader-home__note--error" role="alert">{{ error }}</p>
    <p v-else-if="loading && !home" class="reader-home__note">Loading articles…</p>
    <p v-else-if="home && !topics.length" class="reader-home__note">
      {{ search.trim() ? 'No articles match your search.' : 'No articles are published yet.' }}
    </p>

    <div v-if="topics.length" class="reader-home__body" :class="{ 'reader-home__body--with-nav': showTopicNav }">
      <nav v-if="showTopicNav" class="topic-nav" aria-label="Topics">
        <p class="topic-nav__label">Topics</p>
        <ul class="topic-nav__list">
          <li v-for="(topic, index) in topics" :key="topic.name">
            <button
              type="button"
              class="topic-nav__item"
              :style="{ '--topic-color': topic.color }"
              :aria-label="`${topic.name}, ${articleCount(topic)}`"
              @click="jumpTo(index)"
            >
              <span class="topic-dot" aria-hidden="true" />
              <span class="topic-nav__name">{{ topic.name }}</span>
              <span class="topic-nav__count">{{ topic.articles.length }}</span>
            </button>
          </li>
        </ul>
      </nav>

      <div class="topics">
        <section
          v-for="(topic, index) in topics"
          :id="topicId(index)"
          :key="topic.name"
          class="topic"
          :style="{ '--topic-color': topic.color }"
          :aria-label="topic.name"
        >
          <h2 class="topic__name">
            <span class="topic-tile" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20" /></svg>
            </span>
            {{ topic.name }}
            <span class="topic__count">{{ articleCount(topic) }}</span>
          </h2>
          <ReaderArticleList :articles="topic.articles" />
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.reader-home {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.reader-home__tools {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.search {
  position: relative;
  display: block;
}

.search__icon {
  position: absolute;
  left: 16px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--muted);
  pointer-events: none;
}

.search__input {
  width: 100%;
  height: 48px;
  padding: 0 16px 0 46px;
  border: 1px solid var(--o12);
  border-radius: var(--radius-input);
  background: var(--surface);
  color: var(--text);
  font: inherit;
  font-size: 15px;
  transition: border-color var(--transition-fast), box-shadow var(--transition-fast);
}

.search__input::placeholder {
  color: var(--text-placeholder);
}

.search__input:focus {
  outline: none;
  border-color: var(--accent-border);
  box-shadow: 0 0 0 3px var(--ring-focus);
}

.reader-home__note {
  margin: 0;
  padding: 28px 20px;
  border: 1px dashed var(--o12);
  border-radius: var(--radius-card);
  text-align: center;
  font-size: 14px;
  color: var(--muted);
}

.reader-home__note--error {
  border-style: solid;
  border-color: var(--coral-border);
  background: var(--coral-bg);
  color: var(--c-coral);
}

.reader-home__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 28px;
  align-items: start;
}

.reader-home__body--with-nav {
  grid-template-columns: 220px minmax(0, 1fr);
}

/* The topic list stays beside the articles as they scroll */
.topic-nav {
  position: sticky;
  top: 16px;
}

.topic-nav__label {
  margin: 0 0 8px 10px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--faint);
}

.topic-nav__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.topic-nav__item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 9px 10px;
  border: none;
  border-radius: var(--radius-md);
  background: none;
  color: var(--text2);
  font: inherit;
  font-size: 14px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.topic-nav__item:hover {
  background: var(--o05);
  color: var(--text);
}

.topic-nav__item:focus-visible {
  outline: none;
  box-shadow: 0 0 0 2px var(--ring-focus);
}

.topic-dot {
  width: 8px;
  height: 8px;
  flex-shrink: 0;
  border-radius: var(--radius-full);
  background: var(--topic-color);
}

.topic-nav__name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.topic-nav__count {
  font-size: 12px;
  color: var(--faint);
  font-variant-numeric: tabular-nums;
}

.topics {
  display: flex;
  flex-direction: column;
  gap: 28px;
}

.topic {
  scroll-margin-top: 16px;
}

.topic__name {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0 0 12px;
  font-size: 16px;
  font-weight: 700;
  color: var(--text);
}

.topic-tile {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  border-radius: var(--radius-md);
  background: color-mix(in srgb, var(--topic-color) 16%, transparent);
  color: var(--topic-color);
}

.topic__count {
  font-size: 13px;
  font-weight: 500;
  color: var(--muted);
}

/* Narrow screens: the topics become a row of chips above the articles */
@media (max-width: 900px) {
  .reader-home__body--with-nav {
    grid-template-columns: minmax(0, 1fr);
    gap: 20px;
  }

  .topic-nav {
    position: static;
  }

  .topic-nav__label {
    display: none;
  }

  .topic-nav__list {
    flex-direction: row;
    gap: 8px;
    overflow-x: auto;
    padding-bottom: 2px;
    scrollbar-width: none;
  }

  .topic-nav__item {
    width: auto;
    padding: 7px 12px;
    border: 1px solid var(--o10);
    border-radius: var(--radius-pill);
    white-space: nowrap;
  }

  .topic-nav__name {
    overflow: visible;
  }
}

@media (prefers-reduced-motion: reduce) {
  .search__input,
  .topic-nav__item {
    transition: none;
  }
}
</style>

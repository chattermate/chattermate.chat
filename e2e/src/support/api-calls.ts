import type { Page } from '@playwright/test'

const API_PATH = /\/api\/v1(\/.*)/

/** The API paths a page asks for (GET) while `act` runs, in order. */
export async function apiReadsDuring(page: Page, act: () => Promise<void>): Promise<string[]> {
  const reads: string[] = []
  const note = (request: { method(): string; url(): string }) => {
    const path = API_PATH.exec(new URL(request.url()).pathname)?.[1]
    if (path && request.method() === 'GET') reads.push(path)
  }
  page.on('request', note)
  try {
    await act()
  } finally {
    page.off('request', note)
  }
  return reads
}

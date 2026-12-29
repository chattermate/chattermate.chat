import { describe, expect, it } from 'vitest'
import { CHAT_PREVIEW_MAX, chatPreviewScale } from '@/utils/chatPreviewFit'

const standard = { windowWidth: 400, windowHeight: 600 }

describe('chatPreviewScale', () => {
    it('draws a window that fits at its real size', () => {
        expect(chatPreviewScale(standard, 452)).toBe(1)
        expect(chatPreviewScale(standard)).toBe(1)
    })

    it('shrinks a window past the preview bounds', () => {
        expect(chatPreviewScale({ windowWidth: 960, windowHeight: 600 })).toBe(CHAT_PREVIEW_MAX.width / 960)
        expect(chatPreviewScale({ windowWidth: 400, windowHeight: 800 })).toBe(CHAT_PREVIEW_MAX.height / 800)
    })

    it('shrinks a window wider than the column it sits in', () => {
        expect(chatPreviewScale(standard, 300)).toBe(0.75)
    })

    it('ignores a column not measured yet', () => {
        expect(chatPreviewScale(standard, null)).toBe(1)
        expect(chatPreviewScale(standard, 0)).toBe(1)
    })
})

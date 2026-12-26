/*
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

/** Makes a photo light enough to send in a message. */

const TARGET_BYTES = 500 * 1024
const MAX_SIDE = 1920
const FIRST_QUALITY = 0.9
const LOWEST_QUALITY = 0.3
const QUALITY_STEP = 0.1
// Drawn again these stay what they are; a GIF would lose its motion and a WebP
// would come out as a JPEG under a WebP name
const REDRAWN_TYPES = new Set(['image/jpeg', 'image/png'])

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = () => reject(new Error('Failed to load image'))
    image.src = url
  })
}

function drawn(image: HTMLImageElement): HTMLCanvasElement {
  const scale = Math.min(1, MAX_SIDE / Math.max(image.width, image.height))
  const canvas = document.createElement('canvas')
  canvas.width = image.width * scale
  canvas.height = image.height * scale
  const context = canvas.getContext('2d')
  if (!context) throw new Error('Failed to get canvas context')
  context.drawImage(image, 0, 0, canvas.width, canvas.height)
  return canvas
}

const encoded = (canvas: HTMLCanvasElement, type: string, quality: number): Promise<Blob | null> =>
  new Promise((resolve) => canvas.toBlob(resolve, type, quality))

/** The image drawn again, smaller and without what the camera wrote in it (where
 * it was taken); the original when it can't be */
export async function compressImage(file: Blob, type: string): Promise<Blob> {
  if (!REDRAWN_TYPES.has(type)) return file
  const url = URL.createObjectURL(file)
  try {
    const canvas = drawn(await loadImage(url))
    let light: Blob = file
    for (let quality = FIRST_QUALITY; quality >= LOWEST_QUALITY; quality -= QUALITY_STEP) {
      light = (await encoded(canvas, type, quality)) ?? light
      // PNG has no quality to lower
      if (light.size <= TARGET_BYTES || type === 'image/png') break
    }
    return light
  } catch (error) {
    console.error('Image compression failed, sending the original:', error)
    return file
  } finally {
    URL.revokeObjectURL(url)
  }
}

/** A file as a person picks it from their device. */
export interface FileToSend {
  name: string
  mimeType: string
  content: string | Buffer
}

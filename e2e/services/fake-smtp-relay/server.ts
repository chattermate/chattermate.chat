// A main mail relay that has used up its quota: it greets, says hello and
// refuses every message with a temporary 452, as a relay over its daily limit
// does. .env.e2e makes it the backend's SMTP_SERVER with Mailpit behind it as
// SMTP_FALLBACK_SERVER, so every email the stack sends proves the failover.
//
//   SMTP  --smtp-port     the relay itself
//   GET   /health         up
//   GET   /attempts       { attempts } messages it was asked to take (and refused)
//
// Run: node services/fake-smtp-relay/server.ts --port 14050 --smtp-port 11026

import { createServer as createHttpServer } from 'node:http'
import { createServer as createSmtpServer, type Socket } from 'node:net'

const REFUSAL = '452 4.5.3 Daily sending limit reached, try again later'

let attempts = 0

function arg(name: string): number {
  const value = Number(process.argv[process.argv.indexOf(`--${name}`) + 1])
  if (!Number.isInteger(value) || value <= 0) throw new Error(`--${name} <port> is required`)
  return value
}

function converse(socket: Socket): void {
  socket.setEncoding('utf8')
  socket.write('220 fake-smtp-relay ready\r\n')
  let pending = ''
  socket.on('data', (chunk: string) => {
    pending += chunk
    for (let end = pending.indexOf('\r\n'); end >= 0; end = pending.indexOf('\r\n')) {
      const command = pending.slice(0, end).split(' ')[0].toUpperCase()
      pending = pending.slice(end + 2)
      if (command === 'EHLO' || command === 'HELO') socket.write('250 fake-smtp-relay\r\n')
      else if (command === 'MAIL') { attempts += 1; socket.write(`${REFUSAL}\r\n`) }
      else if (command === 'QUIT') { socket.end('221 bye\r\n'); return }
      else socket.write('250 ok\r\n')
    }
  })
  socket.on('error', () => socket.destroy())
}

createSmtpServer(converse).listen(arg('smtp-port'), '127.0.0.1')

createHttpServer((req, res) => {
  res.setHeader('content-type', 'application/json')
  if (req.url === '/health') res.end('{"status":"ok"}')
  else if (req.url === '/attempts') res.end(JSON.stringify({ attempts }))
  else { res.statusCode = 404; res.end('{}') }
}).listen(arg('port'), '127.0.0.1')

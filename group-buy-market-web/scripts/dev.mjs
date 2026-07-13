import http from 'node:http'
import { existsSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'

const webDirectory = fileURLToPath(new URL('../', import.meta.url))
const projectDirectory = resolve(webDirectory, '..')
const agentDirectory = resolve(projectDirectory, 's-pay-agent')
const agentPort = 8808
const startupTimeoutMs = 8_000
const pythonCandidates = process.env.S_PAY_AGENT_PYTHON
  ? [process.env.S_PAY_AGENT_PYTHON]
  : [
      'E:\\ANACONDA\\python.exe',
      'C:\\Users\\Administrator\\miniconda3\\python.exe',
      process.env.PYTHON || 'python',
    ].filter((candidate, index, values) =>
      (candidate === 'python' || existsSync(candidate)) && values.indexOf(candidate) === index,
    )

let agentProcess
let startedAgent = false
let stopping = false

function agentIsHealthy() {
  return new Promise((resolveHealth) => {
    const request = http.get(`http://127.0.0.1:${agentPort}/health`, (response) => {
      response.resume()
      resolveHealth(response.statusCode === 200)
    })
    request.setTimeout(700, () => request.destroy())
    request.on('error', () => resolveHealth(false))
  })
}

function delay(milliseconds) {
  return new Promise((resolveDelay) => setTimeout(resolveDelay, milliseconds))
}

async function waitForAgent(process) {
  const deadline = Date.now() + startupTimeoutMs
  while (Date.now() < deadline) {
    if (await agentIsHealthy()) return true
    if (process.exitCode !== null) return false
    await delay(250)
  }
  return false
}

function stopAgent() {
  stopping = true
  if (startedAgent && agentProcess && !agentProcess.killed) agentProcess.kill()
}

async function ensureAgent() {
  if (await agentIsHealthy()) {
    console.log('[agent] Reusing the healthy service on http://127.0.0.1:8808')
    return
  }

  for (const pythonExecutable of pythonCandidates) {
    console.log(`[agent] Starting with ${pythonExecutable}`)
    agentProcess = spawn(pythonExecutable, ['-m', 's_pay_agent.run_service'], {
      cwd: agentDirectory,
      stdio: 'inherit',
      windowsHide: true,
    })
    startedAgent = true
    agentProcess.on('error', (error) => {
      console.error(`[agent] Failed to start with ${pythonExecutable}: ${error.message}`)
    })
    agentProcess.on('exit', (code) => {
      if (!stopping && code !== 0) {
        console.error(`[agent] ${pythonExecutable} exited with code ${code}`)
      }
    })

    if (await waitForAgent(agentProcess)) return
    if (!agentProcess.killed) agentProcess.kill()
  }

  throw new Error(
    'S Pay Agent did not become healthy on http://127.0.0.1:8808. Set S_PAY_AGENT_PYTHON to a working Python environment.',
  )
}

async function main() {
  await ensureAgent()
  const viteCommand = process.platform === 'win32' ? 'vite.cmd' : 'vite'
  const viteProcess = spawn(viteCommand, ['--host', '0.0.0.0'], {
    cwd: webDirectory,
    stdio: 'inherit',
    shell: process.platform === 'win32',
    windowsHide: true,
  })
  viteProcess.on('exit', (code) => {
    stopAgent()
    process.exitCode = code ?? 0
  })
  viteProcess.on('error', (error) => {
    console.error(`[vite] Failed to start: ${error.message}`)
    stopAgent()
    process.exitCode = 1
  })
}

process.on('SIGINT', stopAgent)
process.on('SIGTERM', stopAgent)

main().catch((error) => {
  console.error(`[dev] ${error.message}`)
  stopAgent()
  process.exitCode = 1
})

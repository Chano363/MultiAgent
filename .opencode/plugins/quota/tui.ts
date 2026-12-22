import { Plugin } from "@opencode/plugin/tui"
import { execFile } from "node:child_process"
import { existsSync } from "node:fs"
import { dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"

const execFileAsync = promisify(execFile)
const SCRIPT_RELATIVE = join(".opencode", "scripts", "codex_quota.py")

function pluginRoot(): string | undefined {
  try {
    return resolve(dirname(fileURLToPath(import.meta.url)), "../../..")
  } catch {
    return undefined
  }
}

function findScript(start: string): string | undefined {
  let dir = resolve(start)
  for (let i = 0; i < 8; i++) {
    const candidate = join(dir, SCRIPT_RELATIVE)
    if (existsSync(candidate)) return candidate
    const parent = dirname(dir)
    if (parent === dir) break
    dir = parent
  }
  return undefined
}

function resolveScript(location?: string): string {
  const starts = [pluginRoot(), location, process.cwd()].filter(
    (value): value is string => Boolean(value),
  )
  for (const start of starts) {
    const found = findScript(start)
    if (found) return found
  }
  throw new Error(
    `找不到 ${SCRIPT_RELATIVE}。请在仓库根目录启动 OpenCode，或确认 .opencode/scripts/codex_quota.py 存在。`,
  )
}

async function runPython(script: string): Promise<string> {
  const candidates: Array<[string, string[]]> =
    process.platform === "win32"
      ? [
          ["python", [script]],
          ["D:\\Anaconda\\python.exe", [script]],
          ["py", ["-3", script]],
        ]
      : [
          ["python3", [script]],
          ["python", [script]],
        ]

  const errors: string[] = []
  for (const [command, args] of candidates) {
    try {
      const { stdout, stderr } = await execFileAsync(command, args, {
        timeout: 30_000,
        windowsHide: true,
        maxBuffer: 1024 * 1024,
        encoding: "utf8",
      })
      const output = String(stdout ?? "").trim()
      if (output) return output
      const error = String(stderr ?? "").trim()
      if (error) errors.push(`${command}: ${error}`)
    } catch (error) {
      errors.push(`${command}: ${error instanceof Error ? error.message : String(error)}`)
    }
  }
  throw new Error(errors.join("\n") || "脚本没有输出")
}

async function queryQuota(location?: string): Promise<string> {
  return runPython(resolveScript(location))
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

export default Plugin.define({
  id: "quota.tui",
  setup(context) {
    console.log("[quota] TUI plugin loaded")
    try {
      context.ui.toast.show({
        message: "Quota plugin loaded",
        variant: "success",
        duration: 2500,
      })
    } catch (error) {
      console.error("[quota] setup toast failed", error)
    }
    context.keymap.layer(() => ({
      mode: "global",
      priority: 10,
      commands: [
        {
          id: "quota.show",
          title: "OpenAI / Codex 额度",
          group: "Quota",
          palette: true,
          slash: { name: "quota" },
          run: async () => {
            console.log("[quota] command invoked")
            try {
              context.ui.toast.show({
                message: "查询 OpenAI / Codex 额度...",
                duration: 1500,
              })
            } catch (error) {
              console.error("[quota] run toast failed", error)
            }

            try {
              const output = await queryQuota(context.location?.directory)
              console.log("[quota] query ok")
              try {
                await context.ui.dialog.alert({
                  title: "OpenAI / Codex 额度",
                  message: output,
                })
              } catch (dialogError) {
                console.error("[quota] dialog failed", dialogError)
                context.ui.toast.show({
                  title: "OpenAI / Codex 额度",
                  message: output,
                  duration: 8000,
                })
              }
            } catch (error) {
              const message = errorMessage(error)
              console.error("[quota] query failed", message)
              try {
                await context.ui.dialog.alert({
                  title: "额度查询失败",
                  message,
                })
              } catch (dialogError) {
                console.error("[quota] dialog failed", dialogError)
                context.ui.toast.show({
                  title: "额度查询失败",
                  message,
                  variant: "error",
                })
              }
            }
          },
        },
      ],
    }))
  },
})

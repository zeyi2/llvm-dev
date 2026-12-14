import type { PluginAPI } from '@ampcode/plugin'
import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { hostname } from 'node:os'

export const description =
	'Blocks unsafe edits/git/builds in /home/mitchell/Projects/llvm-project and enforces warm-base worktrees (local machine only)'

const ALLOWED_HOST = process.env.LLVM_DEV_GUARD_HOST || 'nekoarch'
const GUARD_BIN =
	process.env.LLVM_DEV_GUARD_BIN ||
	'/home/mitchell/Projects/llvm-dev/bin/llvm-agent-guard.py'

function isEnabledOnThisMachine(): boolean {
	if (process.env.LLVM_DEV_GUARD_FORCE === '1') {
		return existsSync(GUARD_BIN)
	}
	return hostname() === ALLOWED_HOST && existsSync(GUARD_BIN)
}

export default function (amp: PluginAPI) {
	amp.on('tool.call', async (event, ctx) => {
		if (!isEnabledOnThisMachine()) {
			return { action: 'allow' }
		}

		const shellCmd = amp.helpers.shellCommandFromToolCall(event)
		const modifiedUris = amp.helpers.filesModifiedByToolCall(event)
		const modifiedFiles = modifiedUris
			? modifiedUris.map((uri) => amp.helpers.filePathFromURI(uri))
			: undefined

		const workspaceDir = ctx.system.workspaceRoot
			? amp.helpers.filePathFromURI(ctx.system.workspaceRoot)
			: process.cwd()

		const inputCwd =
			shellCmd?.dir ||
			(typeof event.input?.cwd === 'string' ? event.input.cwd : undefined) ||
			(typeof event.input?.workdir === 'string' ? event.input.workdir : undefined) ||
			workspaceDir

		const args: Record<string, unknown> = { ...(event.input ?? {}) }
		if (shellCmd?.command && typeof args.command !== 'string' && typeof args.cmd !== 'string') {
			args.command = shellCmd.command
		}
		if (modifiedFiles && modifiedFiles.length > 0) {
			args.modified_files = modifiedFiles
		}

		const payload = {
			toolCall: {
				name: shellCmd ? 'shell_command' : event.tool,
				args,
			},
			cwd: inputCwd,
		}

		const proc = spawnSync('python3', [GUARD_BIN], {
			input: JSON.stringify(payload),
			encoding: 'utf8',
			timeout: 5000,
			env: process.env,
		})

		if (proc.error || proc.status !== 0 || !proc.stdout.trim()) {
			return { action: 'allow' }
		}

		try {
			const parsed = JSON.parse(proc.stdout.trim()) as {
				decision?: string
				reason?: string
			}
			if (parsed.decision === 'deny') {
				return {
					action: 'reject-and-continue',
					message: parsed.reason || 'BLOCKED by llvm-dev-guard.',
				}
			}
		} catch {
			return { action: 'allow' }
		}

		return { action: 'allow' }
	})
}

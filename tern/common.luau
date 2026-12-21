-- Helpers both halves of the Sterna plugin require; each VM runs its own copy.

local common = {}

local SCRIPTS = tern.plugin.dir .. "/../contents/scripts"

-- JSON null (`tern.json.null`, truthy) as nil.
function common.val(x: any): any
	return if x == tern.json.null then nil else x
end

function common.firstLine(text: string): string
	return string.match(text, "[^\n]+") or ""
end

-- Seconds since the epoch of an ISO 8601 time; without an offset it counts as UTC.
function common.epoch(iso: any): number?
	if type(iso) ~= "string" then
		return nil
	end
	local y, m, d, hh, mm, ss = string.match(iso, "^(%d+)-(%d+)-(%d+)T(%d+):(%d+):(%d+)")
	if not y then
		return nil
	end
	local year, month, day = tonumber(y) :: number, tonumber(m) :: number, tonumber(d) :: number
	if month <= 2 then
		year -= 1
	end
	local era = year // 400
	local yoe = year - era * 400
	local doy = (153 * (if month > 2 then month - 3 else month + 9) + 2) // 5 + day - 1
	local doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
	local sign, offsetH, offsetM = string.match(iso, "([+-])(%d%d):?(%d%d)$")
	local offset = if sign then (tonumber(offsetH) :: number) * 3600 + (tonumber(offsetM) :: number) * 60 else 0
	return (era * 146097 + doe - 719468) * 86400
		+ (tonumber(hh) :: number) * 3600
		+ (tonumber(mm) :: number) * 60
		+ (tonumber(ss) :: number)
		- (if sign == "-" then -offset else offset)
end

-- Runs a helper script from contents/scripts: `argv` is the interpreter's argv
-- prefix, a table of the caller's that this extends. `done` gets the process
-- result, or a failed one when the process can't start.
function common.python(argv: { string }, script: string, args: { string }, timeout: number, done: (ProcessResult, ...any) -> ())
	table.insert(argv, SCRIPTS .. "/" .. script)
	for _, a in args do
		table.insert(argv, a)
	end
	local ok, err = pcall(tern.process.run, argv, { timeout_ms = timeout }, done)
	if not ok then
		done({ status = -1, stdout = "", stderr = tostring(err), timed_out = false })
	end
end

return common

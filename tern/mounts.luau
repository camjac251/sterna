local mounts = {}
local open = {}
local function receive(msg, cx)
	local spec = open[msg.id]
	if not spec or spec.token ~= msg.token then return end
	if type(msg.reason) == "string" then
		open[msg.id] = nil
		spec.closed(msg.reason, msg.error, cx)
	elseif type(msg.event) == "table" then
		spec.event(msg.event, cx)
	end
end
local send, active = require("./native/channel")(false, receive, open)
mounts.active = active

function mounts.mount(id, spec)
	spec.token = os.clock()
	open[id] = spec
	send({ op = "mount", id = id, token = spec.token, slot = spec.slot, model = spec.model })
end

function mounts.update(id, model)
	local spec = open[id]
	if spec then send({ op = "update", id = id, token = spec.token, model = model }) end
end

function mounts.unmount(id)
	local spec = open[id]
	if not spec then return false end
	open[id] = nil
	send({ op = "close", id = id, token = spec.token })
	return true
end

return mounts

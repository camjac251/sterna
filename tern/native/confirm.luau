-- The window owns the pending action. Only a positive reply from this alert runs it.
return {
	mount = function(ui, model)
		ui.el("stop", "", "div")
		ui.classes("stop", "sterna-stop-anchor")
		ui.confirm("stop", {
			title = "Stop " .. model.what .. "?",
			message = "This cannot be undone.",
			confirm = "Stop", cancel = "Cancel", default = "cancel", destructive = true,
		})
	end,
	event = function(ui, ev)
		if ev.key == "stop" and ev.ev == "confirm" then
			ui.send("stop", "answer", ev.value)
		end
	end,
}

import { definePluginEntry } from "openclaw/plugin-sdk/plugin-entry";
import { register } from "./notify.js";

export default definePluginEntry({
  id: "clawslip",
  name: "ClawSlip",
  description: "Notify the local Paperang P1 when an agent run ends.",
  register,
});

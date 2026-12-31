import { definePluginEntry } from "openclaw/plugin-sdk/plugin-entry";
import { register } from "./notify.js";

export default definePluginEntry({
  id: "clawslip",
  name: "ClawSlip",
  description: "Print short Paperang P1 notifications via remote ClawSlip Node or local CLI.",
  register,
});

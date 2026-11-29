import { createServer } from "node:http"
import { HttpAgent } from "@ag-ui/client"
import { CopilotRuntime } from "@copilotkit/runtime/v2"
import { createCopilotNodeListener } from "@copilotkit/runtime/v2/node"

const agentUrl = process.env.NAGARSUNO_AGUI_RTI_URL ?? "http://127.0.0.1:8000/api/v1/agui/rti"
const port = Number(process.env.COPILOT_RUNTIME_PORT ?? "8200")

const runtime = new CopilotRuntime({
  agents: {
    rti_fill_agent: new HttpAgent({ url: agentUrl }),
  },
  // Demo/local SPA: shared in-memory threads. Production should identify users.
  threads: { access: "open" },
})

createServer(
  createCopilotNodeListener({
    runtime,
    basePath: "/api/copilotkit",
    cors: true,
  }),
).listen(port, () => {
  console.log(`Copilot Runtime listening at http://127.0.0.1:${port}/api/copilotkit`)
  console.log(`RTI AG-UI agent upstream: ${agentUrl}`)
})

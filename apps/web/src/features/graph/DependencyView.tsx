import { Background, ReactFlow } from "@xyflow/react"
import "@xyflow/react/dist/style.css"
import { useTranslation } from "react-i18next"
import { textValue } from "../../components/form"
import { StatusLine, Surface } from "../../components/ui"
import type { RoutingTask } from "../../domain"

export function DependencyView({ tasks, reasons = [] }: { tasks: RoutingTask[]; reasons?: { task: string; reason: string }[] }) {
  const { t } = useTranslation()
  const prerequisite = new Map(tasks.map((task) => [task.key, task.action]))
  const reasonFor = new Map(reasons.map((item) => [item.task, item.reason]))
  const nodes = tasks.map((task, index) => ({
    id: task.key,
    position: { x: (index % 3) * 280, y: task.depends_on ? 170 : 20 },
    data: { label: [task.action, task.agency, task.status ? textValue(t, task.status) : ""].filter(Boolean).join("\n") },
    draggable: false,
    connectable: false,
    style: { width: 240, whiteSpace: "pre-wrap" as const, fontSize: 14 },
  }))
  const edges = tasks.flatMap((task) => task.depends_on ? [{ id: `${task.depends_on}-${task.key}`, source: task.depends_on, target: task.key }] : [])
  return (
    <Surface className="grid min-w-0 gap-5 p-5 sm:p-6">
      <header className="grid gap-2">
        <p className="text-sm font-semibold uppercase tracking-[0.18em] text-muted">{t("routingTitle")}</p>
        <h2 className="serif text-3xl text-navy">{t("dependencies")}</h2>
        <p className="max-w-2xl text-muted">{t("listNote")}</p>
      </header>
      <ol className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {tasks.map((task) => (
          <li key={task.key} className="grid gap-3 rounded-[26px] bg-[#f6f7f9] px-4 py-4">
            <div className="flex min-w-0 items-start justify-between gap-3">
              <p className="min-w-0 flex-1 break-words font-serif text-xl">{task.action}</p>
              {task.status ? <StatusLine code={task.status} /> : null}
            </div>
            {task.agency ? <p className="text-sm text-muted">{task.agency}</p> : null}
            {task.depends_on ? <p className="rounded-2xl bg-white px-3 py-2 text-sm text-muted">{t("afterTask")} {prerequisite.get(task.depends_on) ?? task.depends_on}</p> : null}
            {reasonFor.get(task.key) ? <p className="mt-2">{t("providerReason")}: {reasonFor.get(task.key)}</p> : null}
          </li>
        ))}
      </ol>
      <div className="hidden min-w-0 md:block" inert>
        <p className="mb-2 text-muted">{t("graphNote")}</p>
        <div className="relative h-80 overflow-hidden rounded-[28px] bg-[#101010] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.08)]">
          <ReactFlow nodes={nodes} edges={edges} fitView nodesDraggable={false} nodesConnectable={false} elementsSelectable={false} panOnDrag={false}>
            <Background />
          </ReactFlow>
        </div>
      </div>
    </Surface>
  )
}

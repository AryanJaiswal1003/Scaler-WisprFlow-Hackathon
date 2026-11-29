import { useEffect, useRef } from "react"
import { ApiError, openEventStream } from "./api"

function stoppedByServer(name: string) {
  return name === "session.expired" || name === "access.revoked"
}

export function useLiveEvents(path: string | null, onEvent: (name: string) => void) {
  const onEventRef = useRef(onEvent)
  onEventRef.current = onEvent
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    let stopped = false
    const wait = () => new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, 1000)
      controller.signal.addEventListener("abort", () => { clearTimeout(timer); resolve() }, { once: true })
    })
    const run = async () => {
      while (!stopped && !controller.signal.aborted) {
        try {
          await openEventStream(path, controller.signal, (event) => {
            onEventRef.current(event.event)
            if (stoppedByServer(event.event)) stopped = true
          })
        } catch (caught) {
          if (controller.signal.aborted || stopped) return
          if (caught instanceof ApiError && (caught.status === 401 || caught.status === 403 || caught.status === 404)) return
        }
        if (stopped || controller.signal.aborted) return
        await wait()
      }
    }
    void run()
    return () => { stopped = true; controller.abort() }
  }, [path])
}

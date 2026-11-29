import { useRef, useState } from "react"
import { api } from "../../services/api"

type DictationOptions = {
  policyVersion?: string
  onTranscript: (transcript: string) => void
  onError: (message: string) => void
  unavailableMessage: string
  failedMessage: string
}

export function useVoiceDictation({ policyVersion, onTranscript, onError, unavailableMessage, failedMessage }: DictationOptions) {
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const [recording, setRecording] = useState(false)

  async function start() {
    if (!policyVersion) {
      onError(unavailableMessage)
      return
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      onError(unavailableMessage)
      return
    }
    await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "MICROPHONE_PROCESSING", granted: true, policy_version: policyVersion }) })
    await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "EXTERNAL_SPEECH_PROCESSING", granted: true, policy_version: policyVersion }) })
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    const recorder = new MediaRecorder(stream)
    streamRef.current = stream
    recorderRef.current = recorder
    chunksRef.current = []
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunksRef.current.push(event.data)
    }
    recorder.onstop = () => {
      const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" })
      stream.getTracks().forEach((track) => track.stop())
      streamRef.current = null
      recorderRef.current = null
      setRecording(false)
      if (blob.size === 0) return
      const body = new FormData()
      body.set("audio", blob, `dictation.${blob.type.includes("webm") ? "webm" : "wav"}`)
      void api<{ transcript: string }>("/api/v1/voice/transcribe", { method: "POST", body })
        .then((result) => onTranscript(result.transcript))
        .catch((caught) => onError(caught instanceof Error ? caught.message : failedMessage))
    }
    setRecording(true)
    recorder.start()
  }

  function stop() {
    recorderRef.current?.stop()
  }

  async function toggle() {
    if (recording) {
      stop()
      return
    }
    try {
      await start()
    } catch (caught) {
      streamRef.current?.getTracks().forEach((track) => track.stop())
      streamRef.current = null
      setRecording(false)
      onError(caught instanceof Error ? caught.message : failedMessage)
    }
  }

  return { recording, toggle, stop }
}

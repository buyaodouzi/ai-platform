import http from './http'

export interface VoiceReply {
  transcript: string
  reply: string
  audio_base64: string | null
}

/**
 * 语音对话：上传录音 → 后端 ASR 转文本 → LLM 生成回复 → TTS 合成回复语音。
 * 返回 { transcript, reply, audio_base64 }；任一环失败按后端契约降级。
 */
export function voiceInteract(audioBlob: Blob, filename = 'recording.mp3') {
  const form = new FormData()
  form.append('file', audioBlob, filename)
  return http
    .post<VoiceReply>('/speech/voice', form, { timeout: 120000 })
    .then((r) => r.data)
}

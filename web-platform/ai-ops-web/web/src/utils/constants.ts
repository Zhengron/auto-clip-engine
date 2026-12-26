export const PIPELINE_STEPS = [
  'preprocessing',
  'transcribing',
  'parsing_script',
  'matching',
  'rendering',
  'subtitling',
]

export const STEP_LABELS: Record<string, string> = {
  preprocessing: '素材预处理',
  transcribing: '语音转文字',
  parsing_script: '脚本解析',
  matching: '素材匹配',
  rendering: '合成渲染',
  subtitling: '字幕烧录',
}

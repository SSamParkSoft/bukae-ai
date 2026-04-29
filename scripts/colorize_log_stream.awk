BEGIN {
  esc = sprintf("%c", 27)
  reset = esc "[0m"
  faint = esc "[2m"
  red = esc "[31m"
  green = esc "[32m"
  yellow = esc "[33m"
  blue = esc "[34m"
  magenta = esc "[35m"
  cyan = esc "[36m"
  bold_red = esc "[1;31m"
  bold_yellow = esc "[1;33m"
  bold_cyan = esc "[1;36m"
}

{
  line = $0
  color = ""

  if (line ~ /(ERROR|Exception|Traceback|Completing activity as failed|signal 처리 실패|ArtifactValidationError|BusinessException)/) {
    color = bold_red
  } else if (line ~ /(WARN|WARNING|Rejecting out-of-order|PayloadSizeWarning|느린 Gemini 호출 감지)/) {
    color = bold_yellow
  } else if (line ~ /(DEBUG)/) {
    color = blue
  } else if (line ~ /(INFO)/) {
    color = green
  }

  gsub(/\[PlanningLLM\]/, bold_cyan "&" reset color, line)
  gsub(/\[GenerationLLM\]/, bold_cyan "&" reset color, line)
  gsub(/\[GenerationGuide\]/, cyan "&" reset color, line)
  gsub(/\[GeminiClient\]/, magenta "&" reset color, line)
  gsub(/\[PT2DetailGap\]/, cyan "&" reset color, line)
  gsub(/Project workflow signal 처리 완료/, cyan "&" reset color, line)
  gsub(/Project workflow signal 처리 실패/, bold_red "&" reset color, line)
  gsub(/generation AI activity 완료/, cyan "&" reset color, line)
  gsub(/generation AI activity 시작/, cyan "&" reset color, line)

  if (line ~ /^==> .* <==$/) {
    print faint line reset
  } else if (color != "") {
    print color line reset
  } else {
    print line
  }
}

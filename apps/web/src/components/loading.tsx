import { LoaderCircle } from "lucide-react"
import { useTranslation } from "react-i18next"

export function LoadingLine() {
  const { t } = useTranslation()
  return <p className="flex items-center gap-2 p-6 text-muted"><LoaderCircle className="size-5 animate-spin" aria-hidden="true" />{t("c_loading")}</p>
}

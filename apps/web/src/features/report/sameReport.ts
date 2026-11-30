// "Has someone reported this already?": an earlier report near here whose photo
// (or words) look like this one. The citizen decides; nothing is merged.

/** An earlier report the server thinks is probably the same problem. */
export type LikelySame = {
  issue_id: string
  category: string
  reported_at: string
  match: "photo" | "words"
  yours: boolean
}

/** The sentence that asks about it, by why it matched and whose it is. */
export function sameReportKey({ match, yours }: Pick<LikelySame, "match" | "yours">) {
  if (yours) return "c_same_yours"
  return match === "photo" ? "c_same_photo" : "c_same_words"
}

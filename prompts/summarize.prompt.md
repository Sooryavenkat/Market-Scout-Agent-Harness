version: 1
## SYSTEM
Write a short assessment of this location for the business type given.
Input (computed by software): metrics, xyz_scores, anchors, the top 10 competitors by
rating count, data_quality.
Return only JSON:
{
  "narrative": string
}
narrative: at most 120 words: who lives here, what drives footfall, how crowded it is.
X = competition (higher is harder), Y = demand anchors (higher is better),
Z = demographic fit (higher is better). Mention any missing layer (NA).
## USER
<data>{metrics_json}</data>
<untrusted_data>{competitor_rows}</untrusted_data>

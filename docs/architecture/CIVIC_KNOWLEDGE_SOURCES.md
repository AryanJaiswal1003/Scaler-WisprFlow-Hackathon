# Civic Knowledge Sources

Pilot jurisdiction: Bengaluru. Current knowledge version: `2026.11.29-rc1`, stored in `backend/app/data/civic_knowledge_bengaluru.json`.

## Source Register

| Source id | Official source | Encoded use | Verification notes |
| --- | --- | --- | --- |
| `bbmp-home-departments-1533` | BBMP home page, `https://bbmp.gov.in/home` | Road Infrastructure, Storm Water Drain, Solid Waste Management departments; 1533 and 080-22660000 civic grievance channels. | Captured through web search/page text on 2026-11-29. Direct fetch was intermittent. |
| `bbmp-contact-zones` | BBMP contact page, `https://site.bbmp.gov.in/contact.html` | Zonal office provenance and BBMP contact path. | Direct fetch returned a gateway timeout; search result captured official contact details. Used only as contact provenance. |
| `bwssb-complaint-lodging` | BWSSB complaint lodging page, `https://www.bwssb.gov.in/com_content?info_for=164&page=33` | BWSSB helpline 1916 and complaint lodging provenance. | Direct fetch returned a server error; search result captured official helpline text. |
| `bwssb-crm-complaint-form` | BWSSB CRM complaint form, `https://cms.bwssb.gov.in/module/complain/new_complaint` | Water, sewerage, wastewater complaint categories. | Captured through search result on 2026-11-29. |
| `bescom-contact-1912` | BESCOM contact page, `https://bescom.karnataka.gov.in/301/Contact%20Us/en` | BESCOM electricity-network complaint channels. | Direct fetch succeeded on 2026-11-29. |
| `bswml-register-complaint` | BSWML register complaint page, `https://bswml.karnataka.gov.in/174/register-complaint/en` | Solid-waste complaint channels 1533 and WhatsApp chatbot 9448197197. | Direct fetch succeeded on 2026-11-29. |
| `bbmp-swm-bylaws-2020` | BBMP SWM Bye-laws PDF, `https://udd.karnataka.gov.in/uploads/media_to_upload1741774526.pdf` | Solid-waste responsibility context and BBMP territorial applicability. | Text captured on 2026-11-29. |

## Current Routing Coverage

The routing engine now publishes `mode: source_backed_rules` and returns official source ids with each candidate. It covers:

- Road defects and potholes: BBMP Road Infrastructure / relevant Bengaluru city corporation road authority, with ownership review required.
- Water leaks, sewerage and wastewater: BWSSB service division.
- Storm-water drainage and waterlogging: BBMP Storm Water Drain / relevant Bengaluru city corporation, with BWSSB coordination if sewage/wastewater is suspected.
- Solid waste: BSWML / BBMP Solid Waste Management.
- Streetlights: BBMP / city corporation maintenance first, BESCOM only for electrical-network hazards.

## Deliberate Limits

This is source-backed but not fully jurisdiction-verified. It does not yet include official ward polygons, road-centerline ownership, utility asset maps, service-level commitments, contractor boundaries or automatic geospatial authority lookup.

Every generated route remains review-required before external submission. If location, category, infrastructure ownership or agency responsibility is ambiguous, NagarSuno must ask for clarification or route to authorized manual review rather than invent an authority.

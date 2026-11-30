# Voice check on a real phone

The automated tests drive the voice flow with a scripted microphone and speaker, and one test plays real audio through Chromium's fake microphone. A real phone is still the only way to hear the voices and to check speech recognition in noise. This takes about 15 minutes per language.

## Setup

- An Android phone with Chrome. Brave and some privacy browsers cannot do speech recognition; the app now says so and falls back to typing.
- Open the app over HTTPS or on `localhost` (browsers block the microphone elsewhere). For a phone on the same network, use a tunnel such as ngrok and set `NAGARSUNO_NGROK_SKIP_WARNING=1` for the browser tests.
- Optional: set `SARVAM_API_KEY` on the API to hear the server voice on phones without a Hindi or Kannada voice.
- In the phone's settings, note which text-to-speech voices are installed (Settings → Accessibility → Text-to-speech output).

## Steps (repeat in English, Hindi and Kannada)

| # | Do | Expect | Pass? |
|---|---|---|---|
| 1 | Open the landing page, pick the language | "Tap and speak" is the first, largest button | |
| 2 | Tap it, allow the microphone, say a problem with a place, e.g. "big pothole near the bus stand", then stop talking | After about 2 seconds the report opens without tapping Send | |
| 3 | Listen | Sahayak says what it understood, a caring line, and asks "You said it is … Is that the place?" | |
| 4 | Say "yes" / "haan" / "ಹೌದು" | The microphone opens again by itself; the review screen opens | |
| 5 | Listen | Sahayak reads "What I understood …" and asks to use the phone's location | |
| 6 | Say "yes" and allow location | The pin appears; Sahayak asks "Shall I send your complaint now?" | |
| 7 | Say "no" | Nothing is sent; Sahayak says to change anything and tap Send | |
| 8 | Tap "Sahayak's voice", reload | It stays Off and Sahayak is silent | |
| 9 | Repeat 2–6 in a noisy place (road, market) | Note mis-heard words and wrong pauses | |
| 10 | Remove the Hindi/Kannada voice from the phone (or use one without it) | With Sarvam: Sahayak still speaks. Without: the yellow "This phone has no … voice" notice | |

Record for each failure: phone model, Android and Chrome versions, language, what was said, and what happened.

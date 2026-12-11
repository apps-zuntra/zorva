# What we can do better than Granola (evidence-based)

## Sample size (read this first)
- **211 reviews, 2 sources**: 194 App Store reviews (36 rated 1-3 stars) + 17 Hacker News comments about Granola.
- The App Store reviews are for Granola's **iOS app**, a companion to its Mac app. The core desktop product is under-represented.
- Not collected: Reddit, G2, Capterra, Trustpilot, Google Play, Granola's own feedback board. So **every theme below is thin to moderate**. Counts are keyword matches on the 36 low-star reviews, checked by hand, and approximate.
- Treat this as direction, not proof. Collect 100+ more from desktop users before betting the company on it.

## 1. What they hate
1. **Recordings fail or are lost** (about 10 of 36 low-star reviews; 1 source, strong tone).
   - "Fails to record and upload. Twice now it has failed to record.  I can’t go back and redo the sessions again." https://apps.apple.com/us/app/id6739429409?see-all=reviews#14624341830
   - "Can’t trust it. Randomly my called failed to upload. It was an important work call and isn’t recoverable." https://apps.apple.com/us/app/id6739429409?see-all=reviews#14534300838
2. **Forced Google login / calendar** (about 9 of 36).
   - "It wants my google login just to take notes?" https://apps.apple.com/us/app/id6739429409?see-all=reviews#13448652220
   - "No Apple Sign In." https://apps.apple.com/us/app/id6739429409?see-all=reviews#14367853895
3. **No access to the audio, so AI output can't be checked** (3 App Store + 1 HN: thin).
   - "A note taker that does not allow you to access audio is useless." https://apps.apple.com/us/app/id6739429409?see-all=reviews#14770549274
   - HN: "they delete your raw audio after transcribing. If the AI hallucinations happen; you have no way to verify." https://news.ycombinator.com/item?id=47750792
4. **Privacy and consent worries** (about 5 App Store + 4 HN: moderate, mixed).
   - HN: "Granola terrifies me." https://news.ycombinator.com/item?id=49091245
   - HN: "I live in a two party consent state and have yet to pull the trigger on an AI transcription service." https://news.ycombinator.com/item?id=50457825
5. **Paywall on your own history** (1 HN comment: thin, unverified by us).
   - HN: "Granola doesn't let you read your own meetings after 30 days." https://news.ycombinator.com/item?id=48531184

## 2. What is missing
- **Mobile / iPad that works** (about 9 of 36). "iPad and iPhone apps lacking." https://apps.apple.com/us/app/id6739429409?see-all=reviews#14565513487
- **In-person and phone-call capture** (3: thin). "Now just need to record inbound phone calls for meetings." https://apps.apple.com/us/app/id6739429409?see-all=reviews#14323435130 / "Does not transcribe well for in-person meeting." https://apps.apple.com/us/app/id6739429409?see-all=reviews#12927530285
- **Control over the summary and the raw note** (1: thin). "I wish there was possibility to edit the raw note and also set the button how heavy should the AI summary be when creating the note." https://apps.apple.com/us/app/id6739429409?see-all=reviews#14026182836
- **Speaker attribution** (1 HN: thin). https://news.ycombinator.com/item?id=47312907
- **Bring your own AI key / no double paying** (1 HN: thin). "I don't want to pay twice for same LLM tokens." https://news.ycombinator.com/item?id=48968135

## 3. What is unsolved
- People in **two-party-consent** places and **regulated jobs** who won't use a tool that records quietly (HN, thin).
- **People who need the recording itself** (lawyers, interviewers, anyone who must verify a quote), not just a summary.
- **Windows users** (unverified: Granola's own posts describe a macOS app; we did not check current platform support).

## Fix plan
| # | Fix | Size | Skill | Evidence |
|---|---|---|---|---|
| 1 | **Never lose a recording**: chunked upload with retry and resume, a "recover last meeting" screen, visible upload status | L | replica-backend | theme 1, about 10/36 |
| 2 | **Keep the audio; click any note line to hear that moment** (verify the AI) | M | replica-build | theme 3, 4 mentions, thin |
| 3 | **Sign in with email/Apple/Microsoft/Google; calendar optional** | S | replica-backend | theme 2, about 9/36 |
| 4 | **Consent and privacy**: recording notice shown in the call, re-announce when someone joins, retention controls, privacy page | M | replica-backend | theme 4, moderate |
| 5 | **No history paywall; full export and import** | S | replica-backend | theme 5, 1 source, thin |
| 6 | **Summary length control and editable raw note** | S | replica-build | 1 review, thin, cheap |
| 7 | **Mobile and in-person/phone recording** | L | replica-build | about 9/36 + 3 |
| 8 | Pricing: generous free tier, optional own API key | n/a | **replica-launch** | thin |

## Positioning options
1. **"Never lose a meeting."** For people who've had an important call fail to record and can't verify what the AI wrote, Zorva makes the recording reliable and keeps the audio so every note line can be checked. *Evidence: themes 1 and 3, about 14 of 36 low-star reviews, 1 App Store source + 1 HN. Moderate.*
2. **"Notes you can trust and prove."** For lawyers, recruiters and consultants who need the receipts, not only the summary. *Evidence: theme 3 + unsolved list. Thin.*
3. **"The notepad that asks first."** For people in consent-sensitive roles and regions: visible consent, you control retention. *Evidence: theme 4. Thin-to-moderate.*

**Recommended: option 1, with option 3's consent features as a secondary pillar.** Reliability has the most evidence and is a promise you can prove in a demo. Warning: it is also a promise you must keep. Our own bot's recording has never been tested on a server, so fix item 1 is not optional.

## Legal notes
Reviewers' words here are research only. Don't quote them on the landing page. Don't use "Granola" in our name or store listing. Never post fake reviews.

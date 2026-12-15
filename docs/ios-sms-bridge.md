# iPhone SMS bridge for Alice

## Goal

Allow Alice (through the Universal MCP Assistant) to create a draft SMS for a phone number, including numbers that are not in Contacts. The iPhone remains the device that sends the SMS through its cellular line.

## Platform constraints

- An MCP server running on Render cannot access an iPhone SIM, Contacts database, Messages app, or Shortcuts directly.
- iOS does not provide a public API for an app or server to silently send carrier SMS in the background.
- Apple's MessageUI composer pre-populates recipients and message text, but the person must review and tap Send. It reports whether the person sent or cancelled; presenting the composer is not proof of delivery.
- iOS Web Push is supported for web apps added to the Home Screen on iOS/iPadOS 16.4 or later. A visible notification can wake the service worker; a user tap is still needed to open the web app.
- The `sms:` URL scheme supports a recipient, but Apple's documented SMS URL format does not include message text. Therefore the PWA must hand off the prepared payload to the user's existing Shortcuts command (or a signed native iOS app) to prefill the message. Do not assume that a plain `sms:` link can prefill the body.

References:
- Apple, Message UI: https://developer.apple.com/documentation/messageui
- Apple, MFMessageComposeViewController: https://developer.apple.com/documentation/messageui/mfmessagecomposeviewcontroller
- Apple, Web Push for web apps: https://developer.apple.com/documentation/usernotifications/sending-web-push-notifications-in-web-apps-and-browsers
- Apple, SMS URL scheme: https://developer.apple.com/library/archive/featuredarticles/iPhoneURLScheme_Reference/SMSLinks/SMSLinks.html

## Proposed user flow

1. The user tells Alice: "Prepare an SMS to +7... with the text ...".
2. Alice calls the MCP tool `create_sms_draft`.
3. The server validates the phone number and message length, creates a short-lived draft, and sends a Web Push notification to the paired iPhone.
4. The user taps the notification. The installed Home Screen web app displays the recipient and full message for review.
5. The user taps **Prepare in Messages**. The PWA passes the recipient and message to a dedicated iOS Shortcut using the Shortcuts URL scheme.
6. The Shortcut opens the native Messages composer. The user checks the recipient, message, and active SIM, then taps Send.
7. The user can mark the draft as cancelled or completed in the PWA. The server must not claim delivery merely because the composer opened.

## Architecture

- MCP tool layer: create/list/cancel SMS drafts. The model must never send a draft automatically; the tool creates a draft only.
- PWA: installable Home Screen web app, pairing screen, notification permission, draft review screen, and hand-off button.
- Service worker: receives Web Push and immediately displays a visible notification (Safari does not support invisible push).
- Persistence: use an external Redis-compatible store (for example Upstash) for paired-device subscription data and expiring drafts. Do not store SMS drafts in GitHub or in source control.
- Push: Web Push with VAPID keys. Store subscription endpoint and encryption keys as secrets/data, never log message bodies or full phone numbers.
- iPhone hand-off: existing user-owned Shortcut receives a structured payload and opens the Messages composer. No silent send.

## Security requirements

- Pair only one explicitly authorized user/device initially.
- Pairing uses a one-time code with a short expiry; never place long-lived credentials in the Shortcut URL.
- Authenticate every draft, subscription, and status request.
- Drafts expire quickly and are deleted after completion/cancellation.
- Do not send phone numbers or message bodies to LLM providers. The MCP tool should receive the already-parsed values and only store/forward them to the paired device.
- Push notification text should be generic ("SMS draft ready") and must not expose patient names, phone numbers, or message content on the lock screen.
- Require explicit user review before opening Messages and an explicit tap on Send in Messages.
- Do not claim a message was delivered based only on opening the composer.

## Implementation phases

1. Add server-side draft API and MCP tools with validation and authentication.
2. Add the PWA, manifest, service worker, and Web Push subscription flow.
3. Add Redis persistence and VAPID configuration to Render.
4. Configure the iPhone Shortcut hand-off and test with the user's own number.
5. Verify cancellation, expiry, duplicate prevention, restart recovery, and privacy behavior before real use.

## Required deployment configuration

- `UPSTASH_REDIS_REST_URL`
- `UPSTASH_REDIS_REST_TOKEN`
- `VAPID_PUBLIC_KEY`
- `VAPID_PRIVATE_KEY`
- `VAPID_SUBJECT` (for example a mailto contact controlled by the owner)

Do not add real values to this repository. Configure them as secret environment variables in Render.

## Acceptance criteria

- Alice can create a draft for a number absent from Contacts.
- The iPhone receives a generic notification while the PWA is closed, provided the PWA was added to the Home Screen and notification permission was granted.
- Tapping the notification opens a review screen showing the exact recipient and message.
- The hand-off opens Messages with the intended recipient and text through the configured Shortcut.
- The user must tap Send; cancellation remains possible.
- A draft is not reported as sent or delivered unless the user explicitly confirms the appropriate state.


## Exact iOS Shortcut configuration

Create or edit the shortcut named exactly **Алиса — отправка сообщений**:

1. Set the shortcut to accept **Text** input (or Any) from the Shortcuts URL scheme.
2. The first action must be **Get Dictionary from Shortcut Input** (Russian UI: «Получить словарь из Входные данные команды»).
3. Add **Get Value for Key** with key `phone`, using the Dictionary output from step 2.
4. Add **Get Value for Key** with key `message`, using the same Dictionary output.
5. Add **Send Message** with the `message` output as the message body and the `phone` output as recipient. Disable any “Show When Run” / “Ask Each Time” recipient prompt if that option is shown; do not hard-code a contact.
6. Remove Share Sheet / “Get from Share Sheet” actions and any “If no input, continue” branch. They are not needed for a URL-scheme launch and can cause the shortcut to continue with empty data.

The PWA launches the shortcut with `input=text&text=...` and passes a JSON string containing `phone` and `message` as Shortcut Input. The first shortcut action must read **Shortcut Input** and convert that text to a Dictionary. The website and shortcut name must match exactly: **Алиса — отправка сообщений** (with an em dash).

Test with a harmless test draft and verify that the phone and body appear before sending. Never tap Send during a diagnostic test.

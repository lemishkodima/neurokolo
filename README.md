# Telegram Subscription Club

Production-oriented backend for a paid Telegram club. It uses Python 3.12+, aiogram 3,
FastAPI, PostgreSQL and WayForPay recurring payments.

## What is implemented

- Telegram personal cabinet with persistent menu.
- External WayForPay checkout-session API and signed payment callbacks.
- Configurable 1, 2, 3, 6, or 12-month recurring payment periods.
- Cancellation at period end through WayForPay `SUSPEND`.
- Personal, expiring join-request links for every channel or forum included in a plan.
- Automatic approval only when the applicant Telegram ID owns the invite and still has
  entitlement to that specific resource; foreign requests are declined and the leaked link is
  revoked.
- Automatic post-payment confirmation with identity-bound join-request buttons immediately after
  the Telegram account and successful checkout are matched.
- Automatic removal from all plan resources after expiration and an optional grace period.
- Multiple public plans and arbitrary plan-to-resource mappings. Users see a choice when at least
  two plans are active; the single-plan choice stays hidden automatically.
- Automatic channel and supergroup registration when the bot is added or removed, with a
  notification to every active administrator after a new resource is connected.
- Rich-text and media-group broadcasts with previews, optional URL buttons, recipient snapshots,
  delivery retries, and per-campaign counters.
- Downloadable styled HTML statistics report.
- Runtime editing of the club description and user-menu button labels, plus configurable rich
  text, media albums, and URL buttons for every main menu action.
- Database-backed administrator access, anchored by immutable bootstrap administrator IDs.
- Referral attribution, qualification after the first payment, and a reward ledger ready for
  bonus-month, discount, or credit rules.
- Idempotent payment event processing and audit-friendly payment history.
- Immutable checkout/subscription amount, currency, and billing-period snapshots; a signed callback
  with mismatched payment terms is recorded for audit but never grants access.
- Entitlement reconciliation across overlapping subscriptions, so expiration of one subscription
  cannot remove access still covered by another.
- Separate API and worker processes so horizontal API scaling cannot run expiration work twice.

## Architecture

Before issuing an invite, the bot checks the user's live Telegram membership. It only
removes a ban with recorded bot provenance and verifies that Telegram has cleared it.
Manual or unknown historical bans require administrator review. Moderation operations
and `chat_member` updates are recorded in `access_events`, independently of subscription
transactions. Repeated join/payment requests reuse an unexpired personal invite and are
serialized per user in PostgreSQL. Access preparation failures notify administrators.

```text
src/club_bot/
├── api.py                  FastAPI endpoints and webhook authentication
├── bot/                    aiogram user/admin routers, states and keyboards
├── domain/                 enums and pure business rules
├── integrations/           WayForPay signing and API adapter
├── services/               users, subscriptions, access, admin, broadcasts, reports
├── models.py               SQLAlchemy persistence model
├── repositories.py         reusable database queries
├── container.py            dependency composition
├── worker.py               expiration/revocation process
└── cli.py                  plan and resource administration
```

The payment provider never directly changes Telegram access. A verified callback changes the
subscription state; the access service derives permitted Telegram resources from the selected
plan. This keeps provider, entitlement, and Telegram concerns separate.

The Telegram interface skips tariff selection while only one offer is active. When two or more
offers are active, it renders a separate signed personal checkout URL for every plan. The public
checkout validates the selected `plan_code` against active database records and always derives
price, currency, and billing period server-side.

## Local setup

1. Create the bot in `@BotFather`.
2. Copy `.env.example` to `.env` and fill in all secrets.
3. Add the bot as an administrator to every private channel and supergroup. It needs permission
   to invite and ban users. Enable Topics in the community supergroup if forum threads are needed.
4. Start PostgreSQL, apply the migration, and run the services:

```bash
docker compose up db -d
docker compose run --rm migrate
docker compose up api worker
```

For a Telegram test environment without a public webhook, run the dedicated polling service:

```bash
docker compose up -d bot worker
docker compose logs -f bot
```

Do not run the polling bot and Telegram webhook API against the same bot token at the same time.

For local bot development without a public Telegram webhook:

```bash
python -m venv .venv
.venv/bin/pip install -e '.[dev]'
PYTHONPATH=src .venv/bin/club-polling
```

WayForPay callbacks still require a public HTTPS URL even when Telegram uses polling.

## Telegram admin panel

Set the permanent owner IDs in `ADMIN_TELEGRAM_IDS` (JSON list) and restart the bot. The default is
`[402152266]`. Then send `/admin` to the bot.

Administrators added through the panel are stored in the database. Their private-chat Telegram
command scope is configured immediately and restored from the database after every API or polling
restart, so `/admin` appears without editing the environment. Removing an administrator also
removes that command scope. If access is denied, the bot replies with the caller's actual Telegram
ID so the owner can correct an ID copied from the wrong account.

The panel supports:

- creating tariffs, editing their names/prices/billing periods, selecting channel/group resources,
  and safely archiving/restoring non-default tariffs;
- reviewing resources captured automatically when the bot is added as an administrator;
- creating rich-text, media, and album broadcasts for all users or active subscribers;
- adding URL buttons to a broadcast and previewing it before queueing;
- downloading an HTML statistics report;
- editing the club description and menu labels;
- editing the formatted `/start` message and the successful-payment message;
- assigning a formatted post, photo/video, media album, and optional URL buttons to each main
  user-menu action;
- enabling isolated WayForPay test checkout for 30 minutes from the admin panel;
- creating, previewing, editing, downloading, and deleting branded HTML entry pages with
  per-page Telegram attribution and approved-payment conversion statistics;
- adding and revoking additional administrator IDs.

For Telegram access management, add the bot as an administrator to every private channel and
supergroup. It needs permissions to create invite links, approve join requests, and restrict
members. If the bot was already present before this version was started, remove and re-add it once
so Telegram emits the membership update used for automatic registration.

When the bot is removed or demoted from administrator, the resource is automatically deactivated,
removed from every tariff, and hidden from the active resource list. All bot administrators receive
a notification. Historical membership records remain intact; after adding the bot back as an
administrator, explicitly attach the resource to the required tariffs again.

When the database has one active tariff, users are never asked to select it. With two or more
active tariffs, `Доєднатися` shows a personal checkout button for every tariff with its name,
price, and billing period.

Tariff deletion is implemented as an archive operation. It removes the tariff from new checkout
choices while preserving historical checkout, payment, subscription, and entitlement records.
The `DEFAULT_PLAN_CODE` tariff cannot be archived, but its display name, price, and billing period
can be edited. Prices are specified for the entire period. Supported periods map directly to
WayForPay recurrence modes: 1, 2, 3, 6, or 12 months. Price and period changes apply only to newly
created checkout sessions because existing checkout and subscription terms are immutable
snapshots.

### User-menu content

Open `/admin` → `✏️ Тексти й кнопки` → `📨 Контент кнопок меню`. The `Доєднатися` content is
shown only to a user with a current entitlement; the bot appends fresh personal join-request
buttons for every channel or group included in the user's tariff. Without an entitlement, the
same user-menu button offers the personal checkout instead.

The `Матеріали` action sends exactly the content configured by an administrator. It can contain
text, one media item, an album, and URL buttons, and it does not create Telegram invite links.
Configured `Техпідтримка` content fully replaces the legacy `SUPPORT_USERNAME` fallback instead
of being followed by a second, stale support message.

After sending the content and `/done`, enter buttons as:

```text
Назва - https://example.com (синій)
Інструкція - https://example.com/help (зелений) ;; Підтримка - tg://resolve?domain=support (червоний)
```

Each line is a keyboard row and `;;` places buttons in the same row. The optional styles are
`синій`, `зелений`, and `червоний`; when omitted, Telegram uses its client-specific default.
The legacy `Назва | URL` syntax remains accepted.

### WayForPay test payments

Open `/admin` → `💳 Оплата WayForPay` → `🧪 Увімкнути тестовий режим`. After confirmation,
all newly created checkout sessions use WayForPay's documented test merchant for 30 minutes.
The mode expires automatically and can also be disabled manually.

Production and test orders have separate `CLUB-*` and `TEST-*` references. Each callback is
verified with the matching merchant key, so switching the admin toggle cannot reinterpret an
already-created order. A successful test callback intentionally exercises the real application
flow and can activate a Telegram subscription/invite, but does not charge real funds. Do not
share the public checkout link while the global test window is active.

The public WayForPay test merchant doesn't create a recurring-payment rule. Test subscription
cancellation is therefore stored locally without calling `SUSPEND`; production cancellation still
requires a successful provider `SUSPEND` before disabling the next charge.

WayForPay documents its integration test merchant separately from production credentials:
https://wiki.wayforpay.com/en/view/852472

### HTML entry pages

Open `/admin` → `🌐 HTML-вступ` to create a public prelanding page. The wizard asks for an
internal name, URL slug, title, channel name, description, and a UTF-8 `.html` document. The
result is available at `https://<membership-domain>/join/<slug>`.

Templates can use these placeholders:

```text
{{landing_title}}
{{channel_title}}
{{landing_description}}
{{avatar_url}}
{{open_url}}
{{download_url}}
```

`avatar_url` contains the current Telegram bot profile photo fetched server-side and cached for
one hour; the bot token is never exposed to the browser. `open_url` is generated as a Telegram
deep link for the current bot. Template values are HTML-escaped. Templates may contain HTML and
inline CSS, but executable scripts, forms, iframes, event-handler attributes, and unknown
placeholders are rejected. A restrictive response Content Security Policy is also applied.

The admin page for each template supports public preview, editing every metadata field, replacing
or downloading the HTML file, and permanent deletion. Deleting a template immediately makes its
public URL return 404.

Every generated `open_url` contains `start=landing_<slug>`. When Telegram sends that `/start`,
the bot records the template, user, and time. Open the template in `/admin` and select
`📈 Переходи та оплати` to see total starts, unique users, users with an approved payment after
the visit, conversion percentage, and the 10 most recent visitors. Repeat starts are retained in
the total while the unique-user metric counts each Telegram account once. Browser page views
without a subsequent Telegram `/start` are intentionally not counted as bot arrivals.

## CLI configuration (alternative)

Create a plan:

```bash
club-admin seed-plan \
  --code base \
  --name "Клуб — базовий" \
  --price 990 \
  --billing-months 1 \
  --currency UAH
```

Register the lesson channel and forum group using their numeric Telegram chat IDs:

```bash
club-admin seed-resource --code lessons --name "Уроки" \
  --chat-id -1001234567890 --type channel
club-admin seed-resource --code community --name "Спільнота" \
  --chat-id -1009876543210 --type supergroup
club-admin attach-resource --plan base --resource lessons
club-admin attach-resource --plan base --resource community
```

Run `club-admin seed-plan` again with the same code to update the plan. Additional tariffs are
created with different codes and linked to any desired resource set.

## Website checkout integration

### Meta Pixel on completion

Pixel `3714470908697594` loads automatically on `/checkout/complete` (rc24,
explicit owner request). No consent UI or main-site consent synchronization is present.
This does not guarantee collection for all visitors or establish consent. The pixel
runs in a sandboxed opaque-origin iframe at `/tracking/meta`, with no referrer and
no access to the parent DOM (which contains the private Telegram claim link).
It therefore reports a clean analytics URL, not the token-bearing completion URL.
No advanced matching or automatic configuration is enabled. This isolation limits
cookie-based attribution; this is not Conversions API or guaranteed ad attribution.

After pixel script load, the page polls for at most two minutes for the
signed initial payment. Purchase uses that payment's amount/currency, not the normal
recurring amount. TEST orders are excluded. A checkout row lock plus an app_settings
`meta_purchase:<checkout UUID>` reservation permits at most one browser emission per
checkout across refreshes/devices. The opaque event ID is stable; no Telegram ID,
email, claim token, or provider reference is sent in the event. A reservation is not
a delivery receipt: blockers, browser closure or network failure can lose an event.
No replay of historical purchases and no server-side CAPI delivery is performed.

### Discounted first period and public links

In Telegram, open `/admin` → tariffs → select a tariff → `🎁 Тріал`.
Enter the trial price, choose Days / Weeks / Months using inline buttons,
then enter the quantity. Review the price, duration, recurring amount and frequency;
only Confirm saves the configuration. Back from the summary returns to quantity.
The summary also offers Edit price (preserves duration and returns to summary)
and Edit duration (unit, then quantity; preserves price). Neither saves immediately.
If recurring terms change while the summary is open, confirmation is rejected;
go Back and regenerate the summary before confirming again.
Each step has Back: quantity → unit → price → tariff. Draft price is retained;
old step buttons are rejected after navigating back.
Cancel by returning to the admin menu; no partial changes are saved.
The tariff's normal price and billing period apply afterwards.
Any positive integer count is accepted (within representable calendar dates), not a preset list.
One week equals seven days.
The first amount must be positive,
have at most two decimal places and be lower than the normal price; zero/free trials
are not implemented. Send `вимкнути` to disable the offer for new checkouts.
Existing checkout and subscription terms do not change when the tariff is edited.

Use `🔗 Оплата з сайту` in the same tariff menu to copy its public
`/checkout?plan_code=...` URL. Publish this URL, not a customer's personal claim link.

Admins can use `/admin` → `🔎 Знайти оплату / Відновити доступ` in a private chat
and enter the WayForPay order reference (not the fiscal receipt number).
The read-only lookup returns the existing personal claim link only for a confirmed,
unbound production checkout without recorded refunds. Verify the buyer before privately
sending the link; do not open it yourself. Bound checkouts show the owner's Telegram ID
instead. Recovery does not extend the paid period or create a new payment/recurring rule.

Each visit creates a separate checkout. After signed payment confirmation, the return
page offers a personal Telegram `start=claim_...` link. The customer opens it and presses
Start; the bot binds the paid checkout to that Telegram account and issues access without
another payment. A pending callback never grants access. If confirmation arrives after
the account is bound, activation happens automatically. Paid links remain claimable after
the unpaid-checkout expiry; validated renewals received before claim are applied once.

The claim URL is a bearer credential: the first Telegram account to claim it becomes its
owner. Keep it private; another account cannot claim it afterwards. A known Telegram
account with a previous paid trial receives the normal price on new bot checkouts.
Anonymous checkout cannot enforce one trial per person before payment because the Telegram
account is not yet known. This is not a card-level anti-abuse mechanism. Ensure the global
WayForPay test window is disabled before publishing a production link.

For the built-in public checkout, direct the club button to:

```text
https://api.example.com/checkout
```

The endpoint creates a checkout server-side and automatically posts the signed form
to WayForPay, so the Telegram button reaches the provider checkout in one click.
The technical form stays hidden during the automatic transition; a visible submit
button remains as a fallback when JavaScript is unavailable.
Every checkout includes a finite `regularCount` (24 by default), the recurrence mode,
the recurring amount, and the first `dateNext`. The product name and fallback page
also state the subscription period, amount, and next charge date so the payer can
recognize that this is a recurring payment.
When checkout is opened from the bot, the button contains a short-lived HMAC-signed owner token.
The API validates it server-side and creates the checkout already bound to that Telegram user.
After a verified `approved` WayForPay callback, the subscription is activated and the bot
immediately sends the configured success message with personal invite links. The
`/checkout/complete` page is informational in this flow; no manual claim is required.

Anonymous website checkout remains supported. For that fallback flow, `GET` or provider `POST`
to `/checkout/complete` provides the personal Telegram claim link.
`INTERNAL_API_KEY` is never exposed to the browser.

For a separate website frontend, its backend can instead call:

The website backend calls:

```http
POST /api/v1/checkout-sessions
X-Internal-API-Key: <INTERNAL_API_KEY>
Content-Type: application/json

{
  "plan_code": null,
  "email": "member@example.com",
  "phone": "+380501234567",
  "referral_code": null,
  "return_url": "https://example.com/payment-complete"
}
```

The response contains:

- `gateway_url`: WayForPay form action;
- `gateway_fields`: signed fields to POST to the WayForPay checkout page;
- `bot_claim_url`: personal Telegram deep link shown after payment;
- `order_reference`: internal/provider correlation ID.

When `plan_code` is omitted or `null`, the API uses `DEFAULT_PLAN_CODE`. The website therefore
does not need to show tariff selection while the club has one offer.

Array fields `productName`, `productCount`, and `productPrice` must be submitted by the website as
WayForPay form array fields (`productName[]`, etc.). Never expose `INTERNAL_API_KEY` in browser
JavaScript.

Configure WayForPay to call `/webhooks/wayforpay`; the checkout payload already includes this
`serviceUrl`. Payment callbacks are accepted only after HMAC-MD5 signature verification.

## Subscription lifecycle

```text
checkout created → paid → claimed in bot → active
                                     ↘ failed renewal → past_due → 24h grace
                                       → STATUS → SUSPEND → revoked
cancel button → WayForPay suspended → active until period end
period end + grace period → expired → removed from all plan resources
```

WayForPay is the source of payment events. The database is the source of entitlement state.
Telegram membership is reconciled from that state by the worker.

An `Approved` callback grants only the paid entitlement. Immediately afterward the API calls
WayForPay `regularApi STATUS`; the bot reports auto-renewal as enabled only for the provider
state `Active`. `Created`, `Confirmed`, `Suspended`, `Removed`, `Completed`, a failed STATUS
request, or `4102 / Rule is not found` all keep auto-renewal disabled without shortening the
already-paid period. Telegram alerts for a missing/non-active rule are disabled by default
(`RECURRING_RULE_ADMIN_ALERTS_ENABLED=false`). The rule is still rechecked by the worker
and exposed through the
`neurokolo_unverified_active_recurring_subscriptions` Prometheus metric.

Cancellation treats WayForPay `4102 / Rule is not found` as an idempotent success:
an absent recurring rule is already unable to charge again, while the paid entitlement
still remains available until its recorded period end.

For a failed recurring payment the bot immediately warns the member. Administrator alerts
for these failures are disabled by default and can be restored with
`FAILED_PAYMENT_ADMIN_ALERTS_ENABLED=true`.
When WayForPay supplies the signed transaction's `repayUrl`, the member gets a
`Повторити оплату` button for that same recurring payment. The worker sends one reminder
before grace expires and a final message after Telegram access is revoked. Successful renewal
clears all dunning state, so old reminders cannot be sent.

Before an overdue production subscription is revoked from Telegram, the worker checks the
WayForPay rule and suspends any still-chargeable recurrence. A provider timeout or rejected
`SUSPEND` keeps Telegram access in place, is retried by the worker, and sends a deduplicated
administrator alert. This prevents an expired member from being charged by an orphaned recurring
rule. A late `Approved` event reactivates the entitlement, resumes a rule auto-suspended by the
expiration race, and sends fresh personal join-request links; an explicit user cancellation is
preserved.

WayForPay recurring callbacks use a derived reference such as
`CLUB-…_WFPREG-123-1` (and `.1` for a retry) and may omit `recToken`. The application
canonicalizes that value back to the original subscription reference before applying an approved
or declined event. To audit or repair callbacks persisted by an older release, run:

```bash
club-admin reconcile-recurring-callbacks
club-admin reconcile-recurring-callbacks --apply
club-admin reconcile-expired-recurring-rules
club-admin reconcile-expired-recurring-rules --apply
```

The first command is read-only. The applying command links each payment before changing the
subscription, so rerunning it cannot extend the same payment twice. Expiration also isolates each
subscription: one Telegram permission failure cannot block the rest of the batch. Telegram does
not permit a bot to remove a channel owner; that entitlement is expired without recording a false
successful access revocation.

`reconcile-expired-recurring-rules` is also dry-run by default. With `--apply` it rechecks every
legacy expired production subscription and suspends only rules that WayForPay still reports as
`Active`; concurrent renewals are detected before the local state is committed.

## Production notes

The member keyboard contains Club entry, My subscription, Support and Cancel only.
After activation, Get access uses an owner-checked join request. Only after approval
does the bot send Access received with an internal channel link; this is not an invite
and grants no access by itself. Existing members receive that channel link on entry.

### Plan audiences

In `/admin → Тарифи й доступ → tariff → Кому показувати`, choose one automatic group:
everyone (default), new/no successful checkout, used trial, current entitlement (including
grace), or previous payer with no current entitlement. Alternatively choose only explicit
Telegram IDs or link-only (hidden from the menu, publicly purchasable).
The Telegram ID editor replaces the full allowlist (up to 100 positive IDs); `-` clears it.
IDs are additive exceptions to the chosen group, not free subscription grants. They can
be configured before a user starts the bot. Restricted audiences require an authenticated
personal bot checkout; anonymous public/internal-API checkout is rejected for those groups.
Menu and checkout enforce the same policy. Changing a group does not modify subscriptions,
existing checkout snapshots, renewals or claims of already purchased access.
Explicitly targeted offers are not collapsed by the generic renewal deduplication.
The additive migration defaults every existing plan to everyone and an empty ID list.

- A confirmed bot unban retains the preceding bot-ban provenance so a returning paid
  member can retry if Telegram reports `kicked` again. Later manual moderation is a
  recovery barrier; unknown bans are not lifted. Joining still requires entitlement.
- After a used trial, the bot offers regular renewal terms without trial promotions.
  Equivalent renewal options (price, currency, period, active resources) are deduplicated.
  Checkout and menu share the same paid-trial eligibility check.

- Access failure admin notifications are muted by default. Set
  `ACCESS_ERROR_ADMIN_ALERTS_ENABLED=true` to enable them. Access checks, retries,
  audit history and error logging continue while notifications are muted.
  Grant failures and revocation failures have distinct messages. Incidents are
  persisted in `app_settings` under `access_notice:` (grant per user, revoke per
  subscription); repeated failures do not resend alerts to already notified admins.
  Successful retries queue a resolution only for admins who received the failure.
  The worker retries failed resolution deliveries, including after a restart.

- Use `compose.production.yml`; it runs Caddy, PostgreSQL, migrations, API, one worker, verified
  backups, and Prometheus. Detailed server instructions are in `ops/README.md`.
- Copy `.env.production.example` to `.env.production` and create the file-based Docker secrets
  documented in `secrets/README.md`. The application rejects placeholder domains, HTTP URLs,
  development database credentials, and short internal/webhook secrets in production mode.
- Caddy terminates HTTPS automatically. Only ports 80/443 are published; PostgreSQL and the
  application port stay inside the Compose network.
- The backup service writes a custom PostgreSQL archive and restores it into a temporary database
  before considering each backup successful.
- Prometheus is bound to localhost port 9090 and alerts on API downtime, elevated 5xx responses,
  and unmatched approved production payments. Unmatched `TEST-*` payments remain visible through
  a separate audit metric without raising a production-critical payment alert.
- Put the API behind HTTPS and restrict the internal checkout endpoint to the website backend.
- Use long random values for both webhook and internal API secrets.
- Set `PAYMENT_GRACE_PERIOD_HOURS=0` for strict removal at the exact paid-through time. A 24-hour
  grace period better accommodates WayForPay's retry on the following day.
- `PAYMENT_GRACE_REMINDER_HOURS_BEFORE` controls how many hours before grace expiry the bot
  sends the one-time reminder (default: `2`).
- Back up PostgreSQL and monitor unmatched approved payments in the `payments` table.
- Use one worker replica unless a distributed scheduler and explicit job-claiming state are added.
- `WAYFORPAY_REGULAR_COUNT` controls the finite number of payments in newly created rules
  (default `24`); `RECURRING_STATUS_RECHECK_MINUTES` controls provider STATUS rechecks.

Production startup:

```bash
docker compose --env-file .env.production -f compose.production.yml config --quiet
docker compose --env-file .env.production -f compose.production.yml up -d --build
docker compose --env-file .env.production -f compose.production.yml ps
```

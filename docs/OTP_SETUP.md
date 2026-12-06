# One-time code (OTP) by WhatsApp or SMS: owner's setup guide

Families open "This is my home" on the QR page by entering the phone or WhatsApp number held for the home and a
6-digit code. The code can arrive on **WhatsApp** (preferred: cheap, no DLT paperwork) or **SMS**. Start with
WhatsApp: the SMS route needs TRAI DLT registration, which takes days.

You (the MAGICS owner) must create the Meta and MSG91 accounts yourself and enter the payment details yourself.
Nobody else, including the developer, should hold your card or your Meta login. The server only needs the
keys listed at the end.

## What the software does

- A family enters a number. The code is sent if it equals the home's phone number or its registered WhatsApp
  number. The answer on screen is always the same ("if this number is registered, a code has been sent"), so
  nobody can find out which number belongs to which home.
- Channel: WhatsApp first when the number is the home's registered WhatsApp number and WhatsApp is set up; else
  SMS. The page shows "Send on WhatsApp" and "Send by SMS" buttons when both are configured, so the family can
  choose.
- `OBS_OTP_PROVIDER=whatsapp+msg91`: if WhatsApp fails (not on WhatsApp, Meta error, timeout) the same code is
  sent by SMS automatically. With WhatsApp only, any matching number is tried on WhatsApp.
- The code and the full phone number are never written to the log (only `***123`).
- The WhatsApp number is optional. Staff and volunteers record it in the household forms (`obs_tag_house`,
  `obs_office_entry`, `obs_household_survey`: "WhatsApp number: same as phone / a different number / no
  WhatsApp"), in the add-on CSV (`whatsapp` column, or `same`), or through `PUT /api/households/{code}/whatsapp`
  (staff roles that can see phone numbers). Giving the number is the household's consent to be messaged the code.
  Ask for it only if the family agrees.

## Part A. WhatsApp (start here)

1. **Meta Business account.** Go to business.facebook.com, create a Business portfolio for MAGICS (use the NGO's
   legal name, address and an official email/domain).
2. **Business verification.** Business settings > Security centre > Start verification. Upload the NGO's
   registration certificate and an address proof (a utility bill or bank statement in the NGO's name). It can
   take from a few days to two weeks. Without it the number is limited to a small daily number of messages, so
   do it before the first camp.
3. **WhatsApp Business Platform app.** Go to developers.facebook.com > My apps > Create app > type "Business" >
   add the **WhatsApp** product and attach it to the MAGICS portfolio. This creates a WhatsApp Business Account
   (WABA).
4. **A dedicated phone number.** Add a number under WhatsApp > API setup > Add phone number. It must be a
   number that is **not registered on the regular WhatsApp or WhatsApp Business app** (a new SIM, or a landline
   or number you can delete from WhatsApp first), and it must be able to receive an SMS or call for the
   verification code. Set the display name (for example "MAGICS Coastal Observatory"; Meta reviews it).
   Note the **Phone number ID** (not the number itself).
5. **Authentication template.** WhatsApp Manager > Message templates > Create template > Category
   **Authentication**. Name it e.g. `obs_otp`. Language: English (add Malayalam too if you want: create the
   same name in Malayalam, wait for approval, then list both in `OBS_WA_LANGS`). Choose the **Copy code**
   button, keep "add security recommendation" on, and set the expiry to 5 minutes. Authentication templates
   have fixed Meta wording and are normally approved within minutes. The server sends the code in the body and in
   the copy-code button, exactly as Meta's API requires.
6. **Permanent token.** Business settings > Users > **System users** > Add (role Admin) > assign the WhatsApp
   app and the WABA with full control > Generate token, choose the app, tick `whatsapp_business_messaging` and
   `whatsapp_business_management`, set expiry **Never**. Copy it once and store it safely. Do not use the
   24-hour test token from the API setup page.
7. **Payment method.** WhatsApp Manager > Payment settings > add a card or other method (you enter it
   yourself). Messages fail once the free allowance is used and there is no payment method.
8. **Set the variables** in the server `.env` (see the end) and restart. Test with your own number and your own
   test household before the camp.

## Part B. SMS through MSG91 (slower: needs DLT)

Indian regulation (TRAI) lets only registered senders send SMS. MSG91 guides you through it.

1. Create an account at msg91.com and complete KYC (NGO documents). Add credit yourself.
2. **DLT registration** with an operator portal (Jio, Airtel, Vodafone Idea/Vi, BSNL; MSG91's panel links to
   them): (a) register the MAGICS **entity** with its documents, (b) register a **header / sender ID** of 6
   letters (for example `OBSKRL`), (c) register a content **template** for the OTP, for example
   `Your Kerala Coastal Observatory code is {#var#}. Valid for 5 minutes. Do not share it.` Approval typically
   takes 2 to 7 working days.
3. In MSG91 > OTP > Templates, add the approved DLT template (it holds the DLT template ID and the sender) and
   copy the MSG91 **template ID**. The OTP placeholder in MSG91's template is `##OTP##`.
4. MSG91 > Authkey: copy your **authkey**.
5. Set the variables below. Test with your own number.

Not built: MSG91's WhatsApp product. WhatsApp goes direct to Meta (Part A), which is simpler and cheaper.

## Costs (check the current rates; they change)

- **WhatsApp:** Meta charges per delivered authentication message, in the rate for the recipient's country, in
  rupees for India, and the rate depends on the template category and Meta's current rate card. The rate card
  and the volume tiers change several times a year, so read the current one at
  developers.facebook.com/docs/whatsapp/pricing before you commit. There is no monthly fee for the Cloud API.
  Failed or undelivered messages are not charged.
- **SMS (MSG91):** a per-SMS price (a few paise to under a rupee, depending on volume) plus MSG91's account and
  DLT costs, which MSG91 and the operator portals list. Costs are in rupees and are prepaid.
- For a camp of a few hundred households each opening the page once or twice, expect small numbers in either
  channel. Watch the first month's invoice and set a spending alert in Meta's billing settings.

## Environment variables

```
OBS_OTP_PROVIDER=whatsapp+msg91      # console | whatsapp | msg91 | whatsapp+msg91

OBS_WA_TOKEN=<permanent system-user token>
OBS_WA_PHONE_NUMBER_ID=<phone number ID>
OBS_WA_TEMPLATE=obs_otp
OBS_WA_LANG=en                       # default template language
OBS_WA_LANGS=en,ml                   # languages that have an approved template (page language is used if listed)
OBS_WA_API_VERSION=21.0

OBS_MSG91_AUTHKEY=<authkey>
OBS_MSG91_TEMPLATE_ID=<MSG91 template ID>
OBS_MSG91_SENDER=OBSKRL              # reference; the sender ID is bound to the DLT template at MSG91
```

Keep these only in the server `.env` (never in the repository, the forms or the web pages). With
`OBS_OTP_PROVIDER=console` in production nothing is sent.

## If a code does not arrive

- WhatsApp: the number may not be on WhatsApp (the SMS fallback covers it when both are set up), the template may
  not be approved yet, the token may have expired (use a system-user token that never expires), or there is no
  payment method. The server log shows only a reason such as `undeliverable`, `auth` or `template_missing`
  with the last 3 digits of the number.
- SMS: the DLT template text must match exactly; a mismatch is rejected by the operator.
- Ask the ASHA to check the phone and WhatsApp numbers held for the home.

## Sources used for the payloads

- WhatsApp authentication templates, copy-code send payload:
  https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/authentication-templates/copy-code-button-authentication-templates/
- Template creation: https://developers.facebook.com/docs/whatsapp/business-management-api/authentication-templates
- MSG91 Send OTP API v5 (`POST https://control.msg91.com/api/v5/otp`): https://docs.msg91.com/otp/send-otp
  (that page could not be fetched while building; the request shape was checked against a secondary description of
  the same API, so confirm with one real test message).

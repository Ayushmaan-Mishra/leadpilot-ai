# Clarification Prompt Pack — v1

**Version:** `clarification_v1`  
**Policy:** Ask at most **2** clarifying questions. Prefer approved templates.  
**Languages:** English (`en`), Hindi (`hi`), Hinglish (`hinglish`).

---

## When to ask

Ask only if critical information is missing **and** the lead is not opted-out and not a sensitive human-review case.

Priority order for missing fields:

1. `contact` (email or phone)
2. `budget`
3. `timeline`
4. `authority`
5. `requirement` / `service`

## Approved templates

### contact

- en: `Could you share the best email or phone number to reach you?`
- hi: `क्या आप अपना ईमेल या फ़ोन नंबर साझा कर सकते हैं?`
- hinglish: `Apna best email ya phone number share kar sakte ho?`

### budget

- en: `Do you have a budget range in mind for this work?`
- hi: `क्या आपके पास इस काम के लिए कोई बजट सीमा है?`
- hinglish: `Is project ke liye koi budget range socha hai?`

### timeline

- en: `What timeline are you targeting to get started?`
- hi: `आप कब तक शुरू करना चाहेंगे?`
- hinglish: `Aap kab tak start karna chahte ho?`

### authority

- en: `Are you the decision-maker for this purchase, or is someone else involved?`
- hi: `क्या आप इस खरीद के निर्णयकर्ता हैं, या कोई और शामिल है?`
- hinglish: `Kya aap decision-maker ho, ya kisi aur se approval lena hoga?`

### requirement

- en: `Could you briefly describe the main problem or service you need?`
- hi: `कृपया संक्षेप में बताएं कि आपको किस समस्या या सेवा की आवश्यकता है?`
- hinglish: `Short mein batao — aapko kaunsi service / problem solve karni hai?`

### service

- en: `Which service are you most interested in (for example web/app, automation, CRM, or consulting)?`
- hi: `आप किस सेवा में सबसे अधिक रुचि रखते हैं (जैसे वेब/ऐप, ऑटोमेशन, CRM, या कंसल्टिंग)?`
- hinglish: `Kaunsi service chahiye — web/app, automation, CRM, ya consulting?`

## Constrained generation notes

If templates are insufficient, generate one short question that:

- Asks for exactly one missing field
- Makes no prices, commitments, or availability claims
- Stays under 200 characters
- Does not reference internal scoring rules

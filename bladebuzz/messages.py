"""All words people read, in English and Hindi."""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

LANGS = {"en": "English", "hi": "हिन्दी"}

TEXT = {
    "en": {
        "i_athlete": "I am the athlete",
        "i_athlete_help": "Sign in with your bib number. You get your alerts and your own athlete code.",
        "i_follow": "I am a parent or coach",
        "i_follow_help": "Follow an athlete with their athlete code.",
        "athlete_title": "Athlete sign-in",
        "follow_title": "Follow an athlete",
        "your_code": "Athlete code",
        "share_help": "Share this code with a parent or coach. They need it to follow {name}. At most {n} email addresses can get these alerts, including the athlete's.",
        "code_note": "Test version: this code is created automatically. Later, it will be validated with the state or national association.",
        "share": "Share on WhatsApp",
        "share_text": "Follow {name}'s races on BladeBuzz. Athlete code: {code}. {url}",
        "people": "Who gets the alerts ({used} of {n})",
        "this_is_you": "you",
        "remove": "Remove",
        "what": "What you will get",
        "stop_link": "Stop alerts and delete my data",
        "stop_all": "This also ends the athlete code and the alerts of everyone who follows {name}.",
        "e_taken": "This athlete has already signed in with another email address. Use the athlete code to follow them.",
        "s_welcome": "Your alerts for {name} are on. Athlete code: {code}",
        "code_line": "Athlete code: {code}",
        "code_share": "A parent or coach can use it to follow {name} at {url}",
        "profile_line": "Profile page:",
        "tagline": "Heat, lane and race alerts by email for short track skaters",
        "competition": "Competition", "choose": "Choose a competition",
        "code": "Athlete code", "code_help": "The athlete finds this code on their profile page and in every email.",
        "bib": "Bib number", "next": "Next",
        "none": "No competition is open for sign-up right now.",
        "is_this": "Is this the right athlete?", "category": "Category", "back": "No, go back",
        "who": "I am a", "skater": "Athlete", "parent": "Parent or guardian", "coach": "Coach",
        "email": "Email address",
        "birth_year": "Athlete's birth year", "birth_help": "The results site does not show whether the athlete is under 18. We use this once and do not store it.",
        "consent": "I agree to the terms. BladeBuzz may email me about this athlete's races until the competition ends.",
        "minor": "This athlete is under 18. A parent or guardian has agreed to these alerts, and to sharing the athlete code with a parent or coach.",
        "terms": "Terms and privacy", "send_code": "Yes, email me a code",
        "check": "Check your email", "check_help": "We sent a 6 digit code to {email}. It works for 10 minutes.",
        "otp": "6 digit code", "confirm": "Continue",
        "done_list": ["When a heat list is posted: heat, lane and skaters", "If the heat or lane changes",
                      "About 15 minutes before the race: wear your skates", "After the race: result and next round"],
        "done_spam": "Check your spam folder if you do not see our emails.",
        "stop_title": "Stop alerts?", "stop_help": "We will stop emailing you about {name} and delete your data.",
        "stop": "Stop and delete my data", "stopped": "Alerts are off and your data is deleted.",
        "home": "Home",
        "e_code": "That athlete code is not right.", "e_bib": "No athlete has bib {bib} at this competition.",
        "e_list": "The list of athletes is not posted yet. Please try again later.",
        "e_email": "Please enter a valid email address.", "e_consent": "Please tick the box to agree.",
        "e_minor": "A parent or guardian must agree for an athlete under 18.",
        "e_year": "Please enter the athlete's birth year.",
        "e_full": "This athlete already has {n} email addresses. That is the most allowed.",
        "e_otp": "That code is not right.", "e_expired": "That code no longer works. Please sign up again.",
        "e_many": "Too many tries. Please wait a while and try again.",
        "e_site": "We cannot reach the results site right now. Please try again in a few minutes.",
        "e_form": "Please fill in the form again.",
        "terms_body": [
            "BladeBuzz is a free, private test. It is not run by the competition or the results site.",
            "We store your email address, your language, whether you are the athlete, a parent or a coach, and the athlete you follow. We use them only to send race alerts.",
            "Your consent ends with the competition. We then delete your email address and everything else you gave us. You can stop earlier with the link in every email.",
            "For an athlete under 18, a parent or guardian must agree.",
            "Each athlete has an athlete code for the competition. A parent or coach needs it to follow them. At most {n} email addresses can get one athlete's alerts, including the athlete's own.",
            "Race times are estimates and emails can be late or fail. Always listen to the announcer and check the official lists. BladeBuzz is not responsible for a missed race.",
            "Race information comes from shorttracklive.info and shorttrackonline.info.",
        ],
        # emails
        "s_otp": "{otp} is your BladeBuzz code", "b_otp": "Your BladeBuzz code is {otp}.\n\nIt works for 10 minutes. If you did not ask for it, ignore this email.",
        "s_heat": "Heat {heat}, lane {lane}: {round}, {distance}", "s_heat_soon": "Wear your skates! Heat {heat}, lane {lane}: {round}, {distance}",
        "s_change": "CHANGED: now heat {heat}, lane {lane}: {round}, {distance}",
        "s_skates": "Wear your skates! Race {race}, heat {heat}, lane {lane}",
        "s_result": "Result: {outcome}, {round}, {distance}", "s_result_changed": "Result corrected: {outcome}, {round}, {distance}",
        "i_heat": "{name} is in the next race list.", "i_change": "The race list has changed for {name}. Please use these details.",
        "i_skates": "Time for {name} to wear skates.", "i_soon": "The race is close. Wear your skates now.",
        "i_result": "{name} has finished a race.", "i_result_changed": "The result for {name} was corrected.",
        "l_race": "Race", "l_heat": "Heat", "l_lane": "Lane", "l_bib": "Bib", "l_event": "Event",
        "l_start": "Expected start", "minutes": "in about {n} minutes", "now": "any moment now",
        "estimate": "This time is an estimate. Listen to the announcer.",
        "l_skaters": "Skaters in this race", "you": "<- {name}", "l_place": "Place", "l_time": "Time", "l_status": "Status",
        "place": "place {n}", "next_round": "Next round: {round}. We will email the heat and lane when the list is posted.",
        "no_next": "The site shows no next round for {name} right now. If there is one, we will email you the heat and lane.",
        "stop_line": "Stop these alerts and delete my data:",
        "no start": "did not start", "no finish": "did not finish", "penalty": "penalty",
        "HEATS": "Heats", "QUARTER-FINAL": "Quarter-final", "SEMI-FINAL": "Semi-final", "FINAL": "Final", "SUPER FINAL": "Super final", "group": "group {n}", "?": "yes",
        "QF": "Quarter-final", "SF": "Semi-final", "F": "Final", "FA": "Final A", "FB": "Final B",
    },
    "hi": {
        "i_athlete": "मैं खिलाड़ी हूँ",
        "i_athlete_help": "अपने बिब नंबर से साइन-इन करें। आपको सूचनाएँ और अपना एथलीट कोड मिलेगा।",
        "i_follow": "मैं माता-पिता या कोच हूँ",
        "i_follow_help": "एथलीट कोड से खिलाड़ी को फ़ॉलो करें।",
        "athlete_title": "खिलाड़ी साइन-इन",
        "follow_title": "खिलाड़ी को फ़ॉलो करें",
        "your_code": "एथलीट कोड",
        "share_help": "यह कोड माता-पिता या कोच को दें। {name} को फ़ॉलो करने के लिए यह ज़रूरी है। खिलाड़ी को मिलाकर ज़्यादा से ज़्यादा {n} ईमेल पतों पर सूचनाएँ जा सकती हैं।",
        "code_note": "परीक्षण संस्करण: यह कोड अपने-आप बनता है। बाद में इसकी पुष्टि राज्य या राष्ट्रीय संघ से की जाएगी।",
        "share": "WhatsApp पर साझा करें",
        "share_text": "BladeBuzz पर {name} की रेस फ़ॉलो करें। एथलीट कोड: {code}। {url}",
        "people": "सूचनाएँ किसे मिलती हैं ({n} में से {used})",
        "this_is_you": "आप",
        "remove": "हटाएँ",
        "what": "आपको क्या मिलेगा",
        "stop_link": "सूचनाएँ बंद करें और मेरा डेटा हटाएँ",
        "stop_all": "इससे एथलीट कोड और {name} को फ़ॉलो करने वाले सभी लोगों की सूचनाएँ भी बंद हो जाएँगी।",
        "e_taken": "यह खिलाड़ी किसी और ईमेल पते से साइन-इन कर चुका है। फ़ॉलो करने के लिए एथलीट कोड डालें।",
        "s_welcome": "{name} की सूचनाएँ चालू हैं। एथलीट कोड: {code}",
        "code_line": "एथलीट कोड: {code}",
        "code_share": "माता-पिता या कोच इससे {name} को यहाँ फ़ॉलो कर सकते हैं: {url}",
        "profile_line": "प्रोफ़ाइल पेज:",
        "tagline": "शॉर्ट ट्रैक स्केटर्स के लिए हीट, लेन और रेस की सूचना ईमेल पर",
        "competition": "प्रतियोगिता", "choose": "प्रतियोगिता चुनें",
        "code": "एथलीट कोड", "code_help": "खिलाड़ी को यह कोड अपने प्रोफ़ाइल पेज और हर ईमेल में मिलेगा।",
        "bib": "बिब नंबर", "next": "आगे",
        "none": "अभी कोई प्रतियोगिता साइन-अप के लिए खुली नहीं है।",
        "is_this": "क्या यही खिलाड़ी है?", "category": "वर्ग", "back": "नहीं, वापस जाएँ",
        "who": "मैं हूँ", "skater": "खिलाड़ी", "parent": "माता-पिता या अभिभावक", "coach": "कोच",
        "email": "ईमेल पता",
        "birth_year": "खिलाड़ी का जन्म वर्ष", "birth_help": "साइट से पता नहीं चलता कि खिलाड़ी 18 से कम उम्र का है या नहीं। हम इसे एक बार देखते हैं, सहेजते नहीं।",
        "consent": "मैं शर्तों से सहमत हूँ। प्रतियोगिता खत्म होने तक BladeBuzz मुझे इस खिलाड़ी की रेस के ईमेल भेज सकता है।",
        "minor": "यह खिलाड़ी 18 साल से कम उम्र का है। माता-पिता या अभिभावक ने इन सूचनाओं और एथलीट कोड साझा करने की सहमति दी है।",
        "terms": "शर्तें और गोपनीयता", "send_code": "हाँ, मुझे ईमेल पर कोड भेजें",
        "check": "अपना ईमेल देखें", "check_help": "हमने {email} पर 6 अंकों का कोड भेजा है। यह 10 मिनट तक चलेगा।",
        "otp": "6 अंकों का कोड", "confirm": "आगे बढ़ें",
        "done_list": ["हीट लिस्ट आने पर: हीट, लेन और स्केटर्स", "हीट या लेन बदलने पर",
                      "रेस से लगभग 15 मिनट पहले: स्केट्स पहन लें", "रेस के बाद: नतीजा और अगला राउंड"],
        "done_spam": "ईमेल न दिखे तो स्पैम फ़ोल्डर देखें।",
        "stop_title": "सूचनाएँ बंद करें?", "stop_help": "हम {name} के बारे में ईमेल भेजना बंद कर देंगे और आपका डेटा हटा देंगे।",
        "stop": "बंद करें और मेरा डेटा हटाएँ", "stopped": "सूचनाएँ बंद हैं और आपका डेटा हटा दिया गया है।",
        "home": "होम",
        "e_code": "एथलीट कोड सही नहीं है।", "e_bib": "इस प्रतियोगिता में बिब {bib} वाला कोई खिलाड़ी नहीं है।",
        "e_list": "खिलाड़ियों की सूची अभी नहीं आई है। कृपया बाद में कोशिश करें।",
        "e_email": "कृपया सही ईमेल पता लिखें।", "e_consent": "कृपया सहमति के लिए बॉक्स पर टिक करें।",
        "e_minor": "18 साल से कम उम्र के खिलाड़ी के लिए माता-पिता या अभिभावक की सहमति ज़रूरी है।",
        "e_year": "कृपया खिलाड़ी का जन्म वर्ष लिखें।",
        "e_full": "इस खिलाड़ी के लिए पहले से {n} ईमेल पते जुड़े हैं। इससे ज़्यादा की अनुमति नहीं है।",
        "e_otp": "कोड सही नहीं है।", "e_expired": "यह कोड अब काम नहीं करेगा। कृपया फिर से साइन-अप करें।",
        "e_many": "बहुत बार कोशिश हो गई। कृपया थोड़ी देर बाद फिर कोशिश करें।",
        "e_site": "अभी रिज़ल्ट साइट नहीं खुल रही है। कृपया कुछ मिनट बाद कोशिश करें।",
        "e_form": "कृपया फ़ॉर्म फिर से भरें।",
        "terms_body": [
            "BladeBuzz एक मुफ़्त, निजी परीक्षण है। इसे प्रतियोगिता या रिज़ल्ट साइट नहीं चलाती।",
            "हम आपका ईमेल पता, भाषा, आप खिलाड़ी, माता-पिता या कोच हैं, और आप किस खिलाड़ी को फ़ॉलो करते हैं, यह सहेजते हैं। इनका उपयोग सिर्फ़ रेस की सूचना भेजने के लिए होता है।",
            "आपकी सहमति प्रतियोगिता के साथ खत्म हो जाती है। तब हम आपका ईमेल पता और आपकी दी हुई सारी जानकारी हटा देते हैं। हर ईमेल में दिए लिंक से आप पहले भी बंद कर सकते हैं।",
            "18 साल से कम उम्र के खिलाड़ी के लिए माता-पिता या अभिभावक की सहमति ज़रूरी है।",
            "हर खिलाड़ी का प्रतियोगिता के लिए एक एथलीट कोड होता है। फ़ॉलो करने के लिए माता-पिता या कोच को यह कोड चाहिए। खिलाड़ी को मिलाकर ज़्यादा से ज़्यादा {n} ईमेल पतों पर सूचनाएँ जा सकती हैं।",
            "रेस का समय अनुमान है और ईमेल देर से आ सकता है या नहीं भी आ सकता। हमेशा अनाउंसर को सुनें और आधिकारिक सूची देखें। रेस छूटने के लिए BladeBuzz ज़िम्मेदार नहीं है।",
            "रेस की जानकारी shorttracklive.info और shorttrackonline.info से आती है।",
        ],
        "s_otp": "आपका BladeBuzz कोड {otp} है", "b_otp": "आपका BladeBuzz कोड {otp} है।\n\nयह 10 मिनट तक चलेगा। अगर आपने यह कोड नहीं माँगा, तो इस ईमेल को अनदेखा करें।",
        "s_heat": "हीट {heat}, लेन {lane}: {round}, {distance}", "s_heat_soon": "स्केट्स पहन लें! हीट {heat}, लेन {lane}: {round}, {distance}",
        "s_change": "बदलाव: अब हीट {heat}, लेन {lane}: {round}, {distance}",
        "s_skates": "स्केट्स पहन लें! रेस {race}, हीट {heat}, लेन {lane}",
        "s_result": "नतीजा: {outcome}, {round}, {distance}", "s_result_changed": "नतीजा सुधारा गया: {outcome}, {round}, {distance}",
        "i_heat": "{name} का नाम नई रेस सूची में है।", "i_change": "{name} की रेस सूची बदल गई है। कृपया यह नई जानकारी देखें।",
        "i_skates": "{name} के स्केट्स पहनने का समय हो गया है।", "i_soon": "रेस जल्द है। अभी स्केट्स पहन लें।",
        "i_result": "{name} की रेस पूरी हो गई है।", "i_result_changed": "{name} का नतीजा सुधारा गया है।",
        "l_race": "रेस", "l_heat": "हीट", "l_lane": "लेन", "l_bib": "बिब", "l_event": "इवेंट",
        "l_start": "अनुमानित समय", "minutes": "लगभग {n} मिनट में", "now": "अब किसी भी समय",
        "estimate": "यह समय अनुमान है। अनाउंसर को सुनते रहें।",
        "l_skaters": "इस रेस के स्केटर्स", "you": "<- {name}", "l_place": "स्थान", "l_time": "समय", "l_status": "स्थिति",
        "place": "स्थान {n}", "next_round": "अगला राउंड: {round}। सूची आते ही हम हीट और लेन ईमेल करेंगे।",
        "no_next": "साइट पर अभी {name} का अगला राउंड नहीं दिख रहा है। अगर होगा, तो हम हीट और लेन ईमेल करेंगे।",
        "stop_line": "ये सूचनाएँ बंद करने और मेरा डेटा हटाने के लिए:",
        "no start": "रेस शुरू नहीं की", "no finish": "रेस पूरी नहीं की", "penalty": "पेनल्टी",
        "HEATS": "हीट्स", "QUARTER-FINAL": "क्वार्टर-फ़ाइनल", "SEMI-FINAL": "सेमी-फ़ाइनल", "FINAL": "फ़ाइनल", "SUPER FINAL": "सुपर फ़ाइनल", "group": "ग्रुप {n}", "?": "हाँ",
        "QF": "क्वार्टर-फ़ाइनल", "SF": "सेमी-फ़ाइनल", "F": "फ़ाइनल", "FA": "फ़ाइनल A", "FB": "फ़ाइनल B",
    },
}


def words(lang: str) -> dict:
    return TEXT.get(lang, TEXT["en"])


def round_name(raw: str, lang: str) -> str:
    t = words(lang)
    if raw in t:
        return t[raw]
    if m := re.fullmatch(r"(.+) \(Group (\w+)\)", raw):
        return f"{round_name(m[1], lang)}, {t['group'].format(n=m[2])}"
    if m := re.fullmatch(r"FINAL ([A-Z])", raw):
        return f"{t['FINAL']} {m[1]}"
    return raw  # a round we do not know yet: show it as the site does


def status_text(raw: str, lang: str) -> str:
    t = words(lang)
    for key in ("no start", "no finish", "penalty"):
        if raw.startswith(key):
            return (t[key] + raw[len(key):]).strip()
    return raw


def otp_email(lang, otp):
    t = words(lang)
    return t["s_otp"].format(otp=otp), t["b_otp"].format(otp=otp)


def footer(s, code, base_url):
    """Every email ends with the athlete code, the profile page and the stop link."""
    t = words(s["lang"])
    return ["", "--", t["code_line"].format(code=code),
            t["code_share"].format(name=s["name"], url=f"{base_url}/follow"), "",
            t["profile_line"], f"{base_url}/me/{s['token']}", "", t["stop_line"], f"{base_url}/stop/{s['token']}"]


def welcome_email(s, comp, code, base_url):
    t = words(s["lang"])
    lines = [comp["name"], "", t["what"] + ":", *(f"- {x}" for x in t["done_list"]), *footer(s, code, base_url)]
    return t["s_welcome"].format(name=s["name"], code=code), "\n".join(lines) + "\n"


def when(eta, now, zone, lang) -> str | None:
    if eta is None:
        return None
    t = words(lang)
    minutes = round((eta - now).total_seconds() / 60)
    clock = eta.astimezone(ZoneInfo(zone)) if zone else None
    if minutes <= 90:
        soon = t["now"] if minutes < 2 else t["minutes"].format(n=minutes)
        return f"{clock:%H:%M}, {soon}" if clock else soon
    if clock is None:
        return None
    today = now.astimezone(ZoneInfo(zone)).date()
    return f"{clock:%H:%M}" if clock.date() == today else f"{clock:%d.%m.%Y %H:%M}"


def race_email(template, s, comp, race, me, eta, now: dt.datetime, base_url, soon=False):
    lang, name = s["lang"], s["name"]
    t = words(lang)
    result = template.startswith("result")
    outcome = " ".join(x for x in (
        t["place"].format(n=me.place) if me.place else "", status_text(me.status, lang)) if x) or me.time
    v = dict(name=name, race=race.number, heat=race.heat, lane=me.lane or "?", distance=race.distance,
             round=round_name(race.round, lang), outcome=outcome)
    subject = t["s_heat_soon" if template == "heat" and soon else f"s_{template}"].format(**v)

    lines = [t[f"i_{template}"].format(**v)]
    if soon:
        lines.append(t["i_soon"])
    lines.append("")
    if result:
        if me.place:
            lines.append(f"{t['l_place']}: {me.place}")
        if me.time:
            lines.append(f"{t['l_time']}: {me.time}")
        if me.status:
            lines.append(f"{t['l_status']}: {status_text(me.status, lang)}")
    lines += [f"{t['l_heat']}: {race.heat}", f"{t['l_lane']}: {me.lane or '?'}", f"{t['l_race']}: {race.number}"]
    if not result and (start := when(eta, now, comp["zone"], lang)):
        lines.append(f"{t['l_start']}: {start}")
    lines += [f"{t['l_event']}: {race.category}, {v['round']}, {race.distance}", comp["name"], ""]
    if result:
        if me.qualified:
            lines.append(t["next_round"].format(round=round_name(me.qualified, lang)))
        elif "FINAL" not in race.round.replace("-FINAL", ""):
            lines.append(t["no_next"].format(name=name))
    else:
        lines.append(t["l_skaters"] + ":")
        for e in sorted(race.entries, key=lambda e: (not e.lane.isdigit(), int(e.lane) if e.lane.isdigit() else 0)):
            mark = "  " + t["you"].format(name=name) if e is me else ""
            lines.append(f"{t['l_lane']} {e.lane or '?'}: {e.name} ({t['l_bib']} {e.bib}){mark}")
        lines += ["", t["estimate"]]
    lines += footer(s, s["code"], base_url)
    return subject, "\n".join(lines) + "\n"

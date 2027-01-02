"""All words people read, in English and Hindi."""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

LANGS = {"en": "English", "hi": "हिन्दी"}

TEXT = {
    "en": {
        "who": "Who is this athlete?",
        "self": "Me",
        "child": "My child",
        "coach": "An athlete I coach",
        "other": "Another athlete",
        "minor": "The athlete is under 18. I am the parent or guardian and I agree to these alerts.",
        "e_minor": "Please tick the box: a parent or guardian must agree for an athlete under 18.",
        "follow": "Yes, follow",
        "mine": "Athletes you follow",
        "mine_help": "We will email {email} about their races.",
        "add": "Follow another athlete",
        "remove": "Stop",
        "stop_everything": "Stop all alerts and delete my data",
        "s_welcome": "Your alerts for {name} are on",
        "profile_line": "Athletes you follow, and add more:",
        "what": "What you will get",
        "tagline": "Heat, lane and race alerts by email for short track skaters",
        "competition": "Competition", "choose": "Choose a competition",
        "bib": "Bib number", "next": "Next",
        "none": "No competition is open for sign-up right now.",
        "is_this": "Is this the right athlete?", "category": "Category", "back": "No, go back",
        "email": "Email address",
        "birth_year": "Athlete's birth year", "birth_help": "The results site does not show whether the athlete is under 18. We use this once and do not store it.",
        "consent": "I agree to the terms. BladeBuzz may email me about this athlete's races until the competition ends.",
        "terms": "Terms and privacy", "send_code": "Yes, email me a code",
        "check": "Check your email", "check_help": "We sent a 6 digit code to {email}. It works for 10 minutes.",
        "otp": "6 digit code", "confirm": "Continue",
        "done_list": ["When a heat list is posted: heat, lane and skaters", "If the heat or lane changes",
                      "About 15 minutes before the race: wear your skates", "After the race: result and next round"],
        "done_spam": "Check your spam folder if you do not see our emails.",
        "stop_title": "Stop alerts for {name}?", 
        "stop": "Stop for this athlete", "stopped": "Alerts are off and the data is deleted.",
        "home": "Home",
        "e_bib": "No athlete has bib {bib} at this competition.",
        "e_list": "The list of athletes is not posted yet. Please try again later.",
        "e_email": "Please enter a valid email address.", "e_consent": "Please tick the box to agree.",
        "e_year": "Please enter the athlete's birth year.",
        "e_otp": "That code is not right.", "e_expired": "That code no longer works. Please sign up again.",
        "e_many": "Too many tries. Please wait a while and try again.",
        "e_site": "We cannot reach the results site right now. Please try again in a few minutes.",
        "e_form": "Please fill in the form again.",
        "terms_body": [
            "BladeBuzz is a free, private test. It is not run by the competition or the results site.",
            "We store your email address, your language, which athletes you follow, and whether each one is you, your child, an athlete you coach or another athlete. We use them only to send race alerts.",
            "Your consent ends with the competition. We then delete your email address and everything else you gave us. You can stop earlier with the link in every email.",
            "An athlete under 18 cannot sign up as themselves. A parent or guardian can sign up for their child and must agree to the alerts.",
            "Anyone can follow any number of athletes. Heat lists and results are already public on the results sites.",
            "Race times are estimates and emails can be late or fail. Always listen to the announcer and check the official lists. BladeBuzz is not responsible for a missed race.",
            "Race information comes from shorttracklive.info and shorttrackonline.info.",
        ],
        # emails
        "s_otp": "{otp} is your BladeBuzz code", "b_otp": "Your BladeBuzz code is {otp}.\n\nIt works for 10 minutes. If you did not ask for it, ignore this email.",
        "s_heat": "heat {heat}, lane {lane}, {round}, {distance}", "s_heat_soon": "heat {heat}, lane {lane}. Wear your skates! {round}, {distance}",
        "s_change": "heat {heat}, lane {lane} (CHANGED), {round}, {distance}",
        "s_skates": "heat {heat}, lane {lane}. Wear your skates! {round}, {distance}",
        "s_result": "heat {heat}, lane {lane}. Result: {outcome}, {round}, {distance}", "s_result_changed": "heat {heat}, lane {lane}. Result corrected: {outcome}, {round}, {distance}",
        "i_heat": "{name} is in the next race list.", "i_change": "The race list has changed for {name}. Please use these details.",
        "i_skates": "Time for {name} to wear skates.", "i_soon": "The race is close. Wear your skates now.",
        "i_result": "{name} has finished a race.", "i_result_changed": "The result for {name} was corrected.",
        "l_race": "Event", "l_heat": "Heat", "l_lane": "Lane", "l_bib": "Bib", "l_event": "Category",
        "l_start": "Expected start", "minutes": "in about {n} minutes", "now": "any moment now",
        "estimate": "This time is an estimate. Listen to the announcer. BladeBuzz is not responsible for a missed race.",
        "l_skaters": "Skaters in this race", "you": "<- {name}", "l_place": "Place", "l_time": "Time", "l_status": "Status",
        "place": "place {n}", "next_round": "Next round: {round}. We will email the heat and lane when the list is posted.",
        "no_next": "The site shows no next round for {name} right now. If there is one, we will email you the heat and lane.",
        "stop_line": "Stop these alerts and delete my data:",
        "no start": "did not start", "no finish": "did not finish", "penalty": "penalty",
        "HEATS": "Heats", "QUARTER-FINAL": "Quarter-final", "SEMI-FINAL": "Semi-final", "FINAL": "Final", "SUPER FINAL": "Super final", "group": "group {n}", "?": "yes",
        "QF": "Quarter-final", "SF": "Semi-final", "F": "Final", "FA": "Final A", "FB": "Final B",
    },
    "hi": {
        "who": "यह खिलाड़ी कौन है?",
        "self": "मैं",
        "child": "मेरा बच्चा",
        "coach": "मेरी कोचिंग का खिलाड़ी",
        "other": "कोई और खिलाड़ी",
        "minor": "खिलाड़ी 18 साल से कम उम्र का है। मैं माता-पिता या अभिभावक हूँ और इन सूचनाओं के लिए सहमत हूँ।",
        "e_minor": "कृपया बॉक्स पर टिक करें: 18 साल से कम उम्र के खिलाड़ी के लिए माता-पिता या अभिभावक की सहमति ज़रूरी है।",
        "follow": "हाँ, फ़ॉलो करें",
        "mine": "आप इन्हें फ़ॉलो करते हैं",
        "mine_help": "हम इनकी रेस के बारे में {email} पर ईमेल भेजेंगे।",
        "add": "किसी और खिलाड़ी को फ़ॉलो करें",
        "remove": "बंद करें",
        "stop_everything": "सारी सूचनाएँ बंद करें और मेरा डेटा हटाएँ",
        "s_welcome": "{name} की सूचनाएँ चालू हैं",
        "profile_line": "आप किन्हें फ़ॉलो करते हैं, और नए जोड़ें:",
        "what": "आपको क्या मिलेगा",
        "tagline": "शॉर्ट ट्रैक स्केटर्स के लिए हीट, लेन और रेस की सूचना ईमेल पर",
        "competition": "प्रतियोगिता", "choose": "प्रतियोगिता चुनें",
        "bib": "बिब नंबर", "next": "आगे",
        "none": "अभी कोई प्रतियोगिता साइन-अप के लिए खुली नहीं है।",
        "is_this": "क्या यही खिलाड़ी है?", "category": "वर्ग", "back": "नहीं, वापस जाएँ",
        "email": "ईमेल पता",
        "birth_year": "खिलाड़ी का जन्म वर्ष", "birth_help": "साइट से पता नहीं चलता कि खिलाड़ी 18 से कम उम्र का है या नहीं। हम इसे एक बार देखते हैं, सहेजते नहीं।",
        "consent": "मैं शर्तों से सहमत हूँ। प्रतियोगिता खत्म होने तक BladeBuzz मुझे इस खिलाड़ी की रेस के ईमेल भेज सकता है।",
        "terms": "शर्तें और गोपनीयता", "send_code": "हाँ, मुझे ईमेल पर कोड भेजें",
        "check": "अपना ईमेल देखें", "check_help": "हमने {email} पर 6 अंकों का कोड भेजा है। यह 10 मिनट तक चलेगा।",
        "otp": "6 अंकों का कोड", "confirm": "आगे बढ़ें",
        "done_list": ["हीट लिस्ट आने पर: हीट, लेन और स्केटर्स", "हीट या लेन बदलने पर",
                      "रेस से लगभग 15 मिनट पहले: स्केट्स पहन लें", "रेस के बाद: नतीजा और अगला राउंड"],
        "done_spam": "ईमेल न दिखे तो स्पैम फ़ोल्डर देखें।",
        "stop_title": "{name} की सूचनाएँ बंद करें?", 
        "stop": "इस खिलाड़ी के लिए बंद करें", "stopped": "सूचनाएँ बंद हैं और आपका डेटा हटा दिया गया है।",
        "home": "होम",
        "e_bib": "इस प्रतियोगिता में बिब {bib} वाला कोई खिलाड़ी नहीं है।",
        "e_list": "खिलाड़ियों की सूची अभी नहीं आई है। कृपया बाद में कोशिश करें।",
        "e_email": "कृपया सही ईमेल पता लिखें।", "e_consent": "कृपया सहमति के लिए बॉक्स पर टिक करें।",
        "e_year": "कृपया खिलाड़ी का जन्म वर्ष लिखें।",
        "e_otp": "कोड सही नहीं है।", "e_expired": "यह कोड अब काम नहीं करेगा। कृपया फिर से साइन-अप करें।",
        "e_many": "बहुत बार कोशिश हो गई। कृपया थोड़ी देर बाद फिर कोशिश करें।",
        "e_site": "अभी रिज़ल्ट साइट नहीं खुल रही है। कृपया कुछ मिनट बाद कोशिश करें।",
        "e_form": "कृपया फ़ॉर्म फिर से भरें।",
        "terms_body": [
            "BladeBuzz एक मुफ़्त, निजी परीक्षण है। इसे प्रतियोगिता या रिज़ल्ट साइट नहीं चलाती।",
            "हम आपका ईमेल पता, भाषा, आप किन खिलाड़ियों को फ़ॉलो करते हैं, और वह आप हैं, आपका बच्चा है, आपकी कोचिंग का खिलाड़ी है या कोई और, यह सहेजते हैं। इनका उपयोग सिर्फ़ रेस की सूचना भेजने के लिए होता है।",
            "आपकी सहमति प्रतियोगिता के साथ खत्म हो जाती है। तब हम आपका ईमेल पता और आपकी दी हुई सारी जानकारी हटा देते हैं। हर ईमेल में दिए लिंक से आप पहले भी बंद कर सकते हैं।",
            "18 साल से कम उम्र का खिलाड़ी खुद साइन-अप नहीं कर सकता। माता-पिता या अभिभावक अपने बच्चे के लिए साइन-अप कर सकते हैं और उनकी सहमति ज़रूरी है।",
            "कोई भी कितने भी खिलाड़ियों को फ़ॉलो कर सकता है। हीट लिस्ट और नतीजे रिज़ल्ट साइटों पर पहले से सार्वजनिक हैं।",
            "रेस का समय अनुमान है और ईमेल देर से आ सकता है या नहीं भी आ सकता। हमेशा अनाउंसर को सुनें और आधिकारिक सूची देखें। रेस छूटने के लिए BladeBuzz ज़िम्मेदार नहीं है।",
            "रेस की जानकारी shorttracklive.info और shorttrackonline.info से आती है।",
        ],
        "s_otp": "आपका BladeBuzz कोड {otp} है", "b_otp": "आपका BladeBuzz कोड {otp} है।\n\nयह 10 मिनट तक चलेगा। अगर आपने यह कोड नहीं माँगा, तो इस ईमेल को अनदेखा करें।",
        "s_heat": "हीट {heat}, लेन {lane}, {round}, {distance}", "s_heat_soon": "हीट {heat}, लेन {lane}। स्केट्स पहन लें! {round}, {distance}",
        "s_change": "हीट {heat}, लेन {lane} (बदलाव), {round}, {distance}",
        "s_skates": "हीट {heat}, लेन {lane}। स्केट्स पहन लें! {round}, {distance}",
        "s_result": "हीट {heat}, लेन {lane}। नतीजा: {outcome}, {round}, {distance}", "s_result_changed": "हीट {heat}, लेन {lane}। नतीजा सुधारा गया: {outcome}, {round}, {distance}",
        "i_heat": "{name} का नाम नई रेस सूची में है।", "i_change": "{name} की रेस सूची बदल गई है। कृपया यह नई जानकारी देखें।",
        "i_skates": "{name} के स्केट्स पहनने का समय हो गया है।", "i_soon": "रेस जल्द है। अभी स्केट्स पहन लें।",
        "i_result": "{name} की रेस पूरी हो गई है।", "i_result_changed": "{name} का नतीजा सुधारा गया है।",
        "l_race": "इवेंट", "l_heat": "हीट", "l_lane": "लेन", "l_bib": "बिब", "l_event": "वर्ग",
        "l_start": "अनुमानित समय", "minutes": "लगभग {n} मिनट में", "now": "अब किसी भी समय",
        "estimate": "यह समय अनुमान है। अनाउंसर को सुनते रहें। रेस छूटने के लिए BladeBuzz ज़िम्मेदार नहीं है।",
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


def footer(s, base_url):
    """Every email ends with the person's own page and the stop link."""
    t = words(s["lang"])
    return ["", "--", "BladeBuzz", t["profile_line"], f"{base_url}/me/{s['token']}",
            "", t["stop_line"], f"{base_url}/stop/{s['token']}"]


def welcome_email(s, comp, base_url):
    t = words(s["lang"])
    lines = [comp["name"], "", t["what"] + ":", *(f"- {x}" for x in t["done_list"]), *footer(s, base_url)]
    return t["s_welcome"].format(name=s["name"]), "\n".join(lines) + "\n"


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


def race_email(template, s, comp, race, me, eta, now: dt.datetime, base_url, soon=False, several=False):
    """`several`: this person follows more than one athlete, so the subject starts with the name."""
    lang, name = s["lang"], s["name"]
    t = words(lang)
    result = template.startswith("result")
    outcome = " ".join(x for x in (
        t["place"].format(n=me.place) if me.place else "", status_text(me.status, lang)) if x) or me.time
    v = dict(name=name, race=race.number, heat=race.heat, lane=me.lane or "?", distance=race.distance,
             round=round_name(race.round, lang), outcome=outcome)
    subject = t["s_heat_soon" if template == "heat" and soon else f"s_{template}"].format(**v)
    subject = f"{name}: {subject}" if several else subject[0].upper() + subject[1:]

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
    lines += footer(s, base_url)
    return subject, "\n".join(lines) + "\n"

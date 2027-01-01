"""A small built-in fitness helper. Keyword rules only: no outside AI service."""
import re


AREAS = {
    "legs": ("leg", "thigh", "glute", "calf", "calves", "squat"),
    "chest": ("chest", "pec"),
    "back": ("back",),
    "shoulders": ("shoulder",),
    "arms": ("arm", "bicep", "tricep"),
    "core": ("core", "abs", "stomach", "belly"),
}

# Band moves that need no door or pole to anchor to.
BAND_MOVES = {
    "arms": ["biceps curl, standing on the band", "overhead triceps extension"],
    "shoulders": ["overhead press, standing on the band", "front raise"],
    "legs": ["lateral band walk", "banded squat", "banded glute bridge"],
    "back": ["bent-over row, standing on the band", "band pull-apart"],
    "chest": ["band chest press with the band behind your back", "banded push-up"],
    "core": ["banded dead bug", "standing band march"],
}

CRISIS = r"suicid|kill myself|end my life|self.?harm|hurt myself|want to die"
EATING = r"starv|purg|throw(ing)? up|vomit|laxative|not eating|stop(ped)? eating|skip(ping)? meals|binge|anorex|bulimi"
PAIN = r"\b(pain|hurts?|injur\w*|dizzy|faint\w*|chest tight\w*|pregnan\w*)\b"


def _areas(text: str) -> list[str]:
    return [area for area, words in AREAS.items() if any(re.search(rf"\b{w}", text) for w in words)]


def nudges(context: dict) -> list[str]:
    """Things worth asking about, based on what is missing today."""
    out = []
    if context["body"] is None:
        out.append("What are your height and weight? You can add them on the Log page.")
    if context["food_total"] == 0:
        out.append("Had anything to eat yet? Log it on the Log page if you like.")
    if context["streak"]:
        out.append(f"You are on a {context['streak']}-day streak. Lovely work.")
    else:
        out.append("A short session today can start a streak. Rest days are fine too.")
    return out


def reply(message: str, context: dict) -> str:
    """Answer one message. `context` holds this user's own data."""
    text = message.lower()
    if re.search(CRISIS, text):
        return ("I'm really glad you said something. Please contact someone now: in India, "
                "Tele-MANAS is free on 14416, and in an emergency call 112. "
                "If you can, tell a person you trust and stay with them.")
    if re.search(EATING, text):
        return ("That sounds hard, and you deserve proper support with it. Please talk to a doctor "
                "or someone you trust soon. Tele-MANAS (14416) is free. "
                "If you feel faint or unwell, get medical care now.")
    if re.search(PAIN, text):
        return ("Please stop the exercise for now. I can't judge pain or health conditions, so check "
                "with a doctor or physiotherapist. Get urgent care for chest pain, fainting or trouble breathing.")

    areas = _areas(text)
    if "band" in text:
        picks = areas or ["arms", "shoulders", "legs"]
        moves = [move for area in picks for move in BAND_MOVES[area][:2]]
        return ("With a resistance band and no anchor, try: " + "; ".join(moves)
                + ". Check the band for tears first and move slowly.")
    if "calorie" in text or "kcal" in text:
        return (f"You have logged {context['food_total']} kcal today. Recipe pages show rough estimates "
                "per serving. For a personal target, ask a doctor or dietitian.")
    if "streak" in text or "consisten" in text:
        return f"Your streak is {context['streak']} day(s) of completed workouts."
    if "weight" in text or "height" in text:
        body = context["body"]
        if body is None:
            return "Nothing logged yet. Add your height and weight on the Log page."
        return f"Your last entry was {body['weight_kg']} kg and {body['height_cm']} cm, on {body['day']}."
    if areas or re.search(r"exercis|workout|dumbbell|equipment|what can i do", text):
        names = [name for name, found in context["exercises"] if not areas or set(found) & set(areas)]
        if not names:
            return "I couldn't find a match for your level and equipment. Check Equipment in your profile."
        label = " and ".join(areas) if areas else "you"
        return f"Exercises for {label} that fit your level and equipment: " + ", ".join(names[:6]) + "."
    return ("I can suggest exercises (try 'arms' or 'resistance band'), and tell you your streak, "
            "today's calories or your last weight entry.")

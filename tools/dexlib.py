"""Helpers shared by the game extractors, so every dex words things the same way."""


def catch_word(rate):
    """How hard a base catch rate (out of 255) is, in words."""
    return ("very hard" if rate < 25 else "hard" if rate < 50 else "moderate" if rate < 150
            else "easy" if rate < 225 else "very easy")


def catch_row(rate):
    return ["Catch rate", "%d/255 (%s to catch)" % (rate, catch_word(rate))]

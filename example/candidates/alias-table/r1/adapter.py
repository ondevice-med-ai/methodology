"""Looks a label up in a fixed table."""


def load(parameters, artifacts, seed):
    return parameters["aliases"]


def predict(case, aliases):
    words = case["input"]["label"].lower().split()
    concept = aliases.get(words[0])
    return {"concept": concept} if concept else None

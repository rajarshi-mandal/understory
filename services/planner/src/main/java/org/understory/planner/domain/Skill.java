package org.understory.planner.domain;

import java.util.Arrays;
import java.util.Optional;
import java.util.stream.Collectors;

public enum Skill {
    HAND_PULL("hand_pull"),
    CUT("cut"),
    HERBICIDE_LICENSED("herbicide_licensed");

    private final String key;

    Skill(String key) {
        this.key = key;
    }

    public String key() {
        return key;
    }

    public static Optional<Skill> fromKey(String key) {
        return Arrays.stream(values()).filter(skill -> skill.key.equals(key)).findFirst();
    }

    public static String acceptedKeys() {
        return Arrays.stream(values()).map(Skill::key).collect(Collectors.joining(", "));
    }
}

package org.understory.planner.domain;

import java.util.EnumSet;
import java.util.Set;

public record Member(String id, String name, Set<Skill> skills, long availableSeconds) {

    public Member {
        skills = skills.isEmpty() ? EnumSet.noneOf(Skill.class) : EnumSet.copyOf(skills);
    }

    public boolean has(Skill skill) {
        return skills.contains(skill);
    }
}

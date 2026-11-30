package org.understory.planner.service;

public enum UnassignedReason {
    NO_QUALIFIED_VOLUNTEER("no_qualified_volunteer"),
    OUT_OF_REACH("out_of_reach"),
    NOT_SELECTED("not_selected");

    private final String key;

    UnassignedReason(String key) {
        this.key = key;
    }

    public String key() {
        return key;
    }
}

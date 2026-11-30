package org.understory.planner.domain;

public record TimeWindow(long openSecond, long closeSecond) {

    public TimeWindow {
        if (openSecond < 0 || closeSecond < openSecond) {
            throw new IllegalArgumentException("Invalid time window [%d, %d]".formatted(openSecond, closeSecond));
        }
    }
}

package org.understory.planner.domain;

public record Effort(long accessSeconds, long effortSeconds, int maxWorkers, long dumpsterSeconds) {

    public Effort {
        if (accessSeconds < 0 || effortSeconds < 0 || maxWorkers < 1 || dumpsterSeconds < 0) {
            throw new IllegalArgumentException("Invalid effort: access %d s, effort %d s, max workers %d, dumpster %d s"
                    .formatted(accessSeconds, effortSeconds, maxWorkers, dumpsterSeconds));
        }
    }

    public static Effort solo(long seconds) {
        return new Effort(0, seconds, 1, 0);
    }

    public int workersFrom(int groupSize) {
        return Math.max(1, Math.min(groupSize, maxWorkers));
    }

    public long secondsFor(int groupSize) {
        return accessSeconds + Math.ceilDiv(effortSeconds, workersFrom(groupSize));
    }
}

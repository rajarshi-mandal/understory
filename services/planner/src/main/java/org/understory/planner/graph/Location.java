package org.understory.planner.graph;

public final class Location {

    private final int index;
    private final String nodeId;
    private final WalkMatrix matrix;

    Location(int index, String nodeId, WalkMatrix matrix) {
        this.index = index;
        this.nodeId = nodeId;
        this.matrix = matrix;
    }

    public String nodeId() {
        return nodeId;
    }

    int index() {
        return index;
    }

    public long walkSecondsTo(Location other) {
        return matrix.seconds(index, other.index);
    }

    public double walkMetersTo(Location other) {
        return matrix.meters(index, other.index);
    }

    @Override
    public String toString() {
        return nodeId;
    }
}

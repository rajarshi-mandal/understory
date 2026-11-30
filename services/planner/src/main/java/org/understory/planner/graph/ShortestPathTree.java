package org.understory.planner.graph;

public final class ShortestPathTree {

    static final int NO_EDGE = -1;

    private final int source;
    private final double[] meters;
    private final int[] viaEdge;

    ShortestPathTree(int source, double[] meters, int[] viaEdge) {
        this.source = source;
        this.meters = meters;
        this.viaEdge = viaEdge;
    }

    public int source() {
        return source;
    }

    public double metersTo(int node) {
        return meters[node];
    }

    public boolean reaches(int node) {
        return meters[node] != Double.POSITIVE_INFINITY;
    }

    int viaEdge(int node) {
        return viaEdge[node];
    }
}

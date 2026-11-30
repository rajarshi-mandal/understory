package org.understory.planner.graph;

import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;

public final class WalkMatrix {

    public static final long UNREACHABLE_SECONDS = 1_000_000_000L;

    private final TrailGraph graph;
    private final ShortestPathTree[] trees;
    private final int[] graphNodes;
    private final long[][] seconds;
    private final double[][] meters;
    private final Map<String, Location> locationsByNodeId = new LinkedHashMap<>();

    private WalkMatrix(TrailGraph graph, List<String> nodeIds, double metersPerSecond) {
        this.graph = graph;
        int size = nodeIds.size();
        trees = new ShortestPathTree[size];
        graphNodes = new int[size];
        seconds = new long[size][size];
        meters = new double[size][size];
        for (int i = 0; i < size; i++) {
            graphNodes[i] = graph.indexOf(nodeIds.get(i));
            trees[i] = graph.shortestPathsFrom(graphNodes[i]);
            locationsByNodeId.put(nodeIds.get(i), new Location(i, nodeIds.get(i), this));
        }
        for (int i = 0; i < size; i++) {
            for (int j = 0; j < size; j++) {
                double legMeters = trees[i].metersTo(graphNodes[j]);
                meters[i][j] = legMeters;
                seconds[i][j] = Double.isInfinite(legMeters)
                        ? UNREACHABLE_SECONDS
                        : Math.round(legMeters / metersPerSecond);
            }
        }
    }

    public static WalkMatrix build(TrailGraph graph, Collection<String> nodeIds, double metersPerSecond) {
        if (!(metersPerSecond > 0) || Double.isInfinite(metersPerSecond)) {
            throw new IllegalArgumentException("Walking speed must be positive: " + metersPerSecond);
        }
        return new WalkMatrix(graph, List.copyOf(new LinkedHashSet<>(nodeIds)), metersPerSecond);
    }

    public Location location(String nodeId) {
        Location location = locationsByNodeId.get(nodeId);
        if (location == null) {
            throw new IllegalArgumentException("Not a planning location: " + nodeId);
        }
        return location;
    }

    public List<double[]> legCoordinates(Location from, Location to) {
        return graph.walkCoordinates(trees[from.index()], graphNodes[to.index()]);
    }

    long seconds(int from, int to) {
        return seconds[from][to];
    }

    double meters(int from, int to) {
        return meters[from][to];
    }
}

package org.understory.planner.graph;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;

public final class TrailGraph {

    private final List<String> nodeIds;
    private final Map<String, Integer> indexById;
    private final double[][] coordinates;
    private final int[] edgeFrom;
    private final int[] edgeTo;
    private final double[] edgeMeters;
    private final double[][][] edgeInterior;
    private final int[][] incidentEdges;

    private TrailGraph(Builder builder) {
        nodeIds = List.copyOf(builder.nodeIds);
        indexById = Map.copyOf(builder.indexById);
        coordinates = builder.coordinates.toArray(double[][]::new);
        int edgeCount = builder.edges.size();
        edgeFrom = new int[edgeCount];
        edgeTo = new int[edgeCount];
        edgeMeters = new double[edgeCount];
        edgeInterior = new double[edgeCount][][];
        int[] degree = new int[nodeIds.size()];
        for (int e = 0; e < edgeCount; e++) {
            Builder.Edge edge = builder.edges.get(e);
            edgeFrom[e] = edge.from();
            edgeTo[e] = edge.to();
            edgeMeters[e] = edge.meters();
            edgeInterior[e] = edge.interior();
            degree[edge.from()]++;
            degree[edge.to()]++;
        }
        incidentEdges = new int[nodeIds.size()][];
        for (int node = 0; node < degree.length; node++) {
            incidentEdges[node] = new int[degree[node]];
        }
        int[] filled = new int[nodeIds.size()];
        for (int e = 0; e < edgeCount; e++) {
            incidentEdges[edgeFrom[e]][filled[edgeFrom[e]]++] = e;
            incidentEdges[edgeTo[e]][filled[edgeTo[e]]++] = e;
        }
    }

    public static Builder builder() {
        return new Builder();
    }

    private int nodeCount() {
        return nodeIds.size();
    }

    public int indexOf(String nodeId) {
        Integer index = indexById.get(nodeId);
        if (index == null) {
            throw new IllegalArgumentException("Unknown trail node: " + nodeId);
        }
        return index;
    }

    private String nodeId(int node) {
        return nodeIds.get(node);
    }

    public ShortestPathTree shortestPathsFrom(int source) {
        record Entry(double meters, int node) {
        }
        double[] meters = new double[nodeCount()];
        int[] viaEdge = new int[nodeCount()];
        Arrays.fill(meters, Double.POSITIVE_INFINITY);
        Arrays.fill(viaEdge, ShortestPathTree.NO_EDGE);
        meters[source] = 0;
        var queue = new PriorityQueue<Entry>(Comparator.comparingDouble(Entry::meters));
        queue.add(new Entry(0, source));
        while (!queue.isEmpty()) {
            Entry entry = queue.poll();
            int node = entry.node();
            if (entry.meters() > meters[node]) {
                continue;
            }
            for (int edge : incidentEdges[node]) {
                int next = otherEnd(edge, node);
                double candidate = meters[node] + edgeMeters[edge];
                if (candidate < meters[next]) {
                    meters[next] = candidate;
                    viaEdge[next] = edge;
                    queue.add(new Entry(candidate, next));
                }
            }
        }
        return new ShortestPathTree(source, meters, viaEdge);
    }

    public List<double[]> walkCoordinates(ShortestPathTree tree, int target) {
        if (!tree.reaches(target)) {
            throw new IllegalArgumentException(
                    "No trail connects %s to %s".formatted(nodeId(tree.source()), nodeId(target)));
        }
        var edges = new ArrayDeque<Integer>();
        for (int node = target; node != tree.source(); node = otherEnd(tree.viaEdge(node), node)) {
            edges.push(tree.viaEdge(node));
        }
        var walk = new ArrayList<double[]>();
        int at = tree.source();
        walk.add(coordinates[at]);
        for (int edge : edges) {
            double[][] interior = edgeInterior[edge];
            boolean forward = edgeFrom[edge] == at;
            for (int i = 0; i < interior.length; i++) {
                walk.add(interior[forward ? i : interior.length - 1 - i]);
            }
            at = otherEnd(edge, at);
            walk.add(coordinates[at]);
        }
        return walk;
    }

    private int otherEnd(int edge, int node) {
        return edgeFrom[edge] == node ? edgeTo[edge] : edgeFrom[edge];
    }

    public static final class Builder {

        private record Edge(int from, int to, double meters, double[][] interior) {
        }

        private final List<String> nodeIds = new ArrayList<>();
        private final Map<String, Integer> indexById = new HashMap<>();
        private final List<double[]> coordinates = new ArrayList<>();
        private final List<Edge> edges = new ArrayList<>();

        private Builder() {
        }

        public Builder addNode(String id, double lon, double lat) {
            if (indexById.putIfAbsent(id, nodeIds.size()) != null) {
                throw new IllegalArgumentException("Duplicate trail node: " + id);
            }
            nodeIds.add(id);
            coordinates.add(new double[] {lon, lat});
            return this;
        }

        public Builder addEdge(String fromId, String toId, double meters, List<double[]> interior) {
            if (!(meters >= 0) || Double.isInfinite(meters)) {
                throw new IllegalArgumentException("Edge length must be a non-negative number: " + meters);
            }
            int from = requireNode(fromId);
            int to = requireNode(toId);
            edges.add(new Edge(from, to, meters, interior.stream().map(double[]::clone).toArray(double[][]::new)));
            return this;
        }

        public TrailGraph build() {
            return new TrailGraph(this);
        }

        private int requireNode(String id) {
            Integer index = indexById.get(id);
            if (index == null) {
                throw new IllegalArgumentException("Edge references unknown trail node: " + id);
            }
            return index;
        }
    }
}

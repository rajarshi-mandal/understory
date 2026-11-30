package org.understory.planner.api;

import java.util.List;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonProperty;

import org.understory.planner.schedule.PlanTotals;

public record PlanResponse(
        List<String> selectedPatchIds,
        List<Route> routes,
        Day day,
        List<UnassignedTask> unassigned,
        Metrics metrics) {

    public record Route(
            String groupId,
            String groupName,
            List<RouteMember> members,
            String startNode,
            String endNode,
            double minutesAvailable,
            List<Stop> stops,
            double returnMin,
            GeoJsonLineString path,
            PlanTotals totals) {
    }

    public record RouteMember(String volunteerId, String name) {
    }

    public record Stop(
            String patchId,
            String species,
            String nodeId,
            double arriveMin,
            double startMin,
            double workMin,
            double departMin,
            double valueM2,
            double accessMin,
            double effortPersonMin,
            int workers) {
    }

    public record Day(double endMin, int people, int groups, List<SiteEnd> sites, Grouping grouping) {
    }

    public record SiteEnd(String nodeId, int people, double lastReturnMin, double loadingMin, double loadingPersonMin,
            double endMin, double minutesAvailable) {
    }

    public record Grouping(String source, int minSize, int maxSize, List<GroupingOption> options) {
    }

    public record GroupingOption(List<Integer> groupSizes, boolean feasible, double valueM2, double endMin,
            double personMinOnSite, boolean chosen) {
    }

    public record UnassignedTask(String patchId, String species, double valueM2, String reason) {
    }

    public record Metrics(
            @JsonProperty("prevented_m2_5yr") double preventedM2FiveYear,
            double[] ci90,
            PlanTotals totals,
            Map<String, PlanTotals> baselines,
            Map<String, BaselinePlan> baselinesDetail,
            SolverStats solver) {
    }

    public record BaselinePlan(List<String> selectedPatchIds, List<BaselineRoute> routes) {
    }

    public record BaselineRoute(String groupId, List<String> patchIds) {
    }

    public record SolverStats(String score, boolean feasible, int candidateTasks, double timeLimitS, long solveMs,
            String warmStart, String fallback) {
    }
}

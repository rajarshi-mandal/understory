package org.understory.planner.api;

import java.util.List;

import com.fasterxml.jackson.annotation.JsonAlias;

public record PlanRequest(
        List<String> propertyIds,
        String date,
        String objective,
        Double minutesAvailable,
        @JsonAlias("solveSeconds") Double solveSeconds,
        Double walkingSpeedMps,
        List<VolunteerInput> volunteers,
        GroupingInput grouping,
        List<TaskInput> tasks,
        GraphInput graph) {

    public record VolunteerInput(
            String id,
            String name,
            List<String> skills,
            String startNode,
            String endNode,
            Double minutesAvailable) {
    }

    public record GroupingInput(Integer minSize, Integer maxSize, List<GroupInput> groups) {
    }

    public record GroupInput(String id, String name, List<String> volunteerIds) {
    }

    public record TaskInput(
            String patchId,
            String species,
            String nodeId,
            Double workMin,
            Double accessMin,
            Double effortPersonMin,
            Integer maxWorkers,
            Double dumpsterPersonMin,
            Double valueM2,
            String requiredSkill,
            TimeWindowInput timeWindow) {

        public static TaskInput solo(String patchId, String species, String nodeId, double workMin, double valueM2,
                String requiredSkill, TimeWindowInput timeWindow) {
            return new TaskInput(patchId, species, nodeId, workMin, null, null, null, null, valueM2, requiredSkill,
                    timeWindow);
        }
    }

    public record TimeWindowInput(Double openMin, Double closeMin) {
    }

    public record GraphInput(String trailhead, List<NodeInput> nodes, List<EdgeInput> edges) {
    }

    public record NodeInput(String id, Double lon, Double lat) {
    }

    public record EdgeInput(String from, String to, Double lengthM, GeoJsonLineString geometry) {
    }
}

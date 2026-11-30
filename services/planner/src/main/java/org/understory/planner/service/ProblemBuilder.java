package org.understory.planner.service;

import java.time.Duration;
import java.util.ArrayList;
import java.util.Collections;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.stream.IntStream;

import org.understory.planner.api.GeoJsonLineString;
import org.understory.planner.api.InvalidRequestException;
import org.understory.planner.api.PlanRequest;
import org.understory.planner.api.PlanRequest.EdgeInput;
import org.understory.planner.api.PlanRequest.GraphInput;
import org.understory.planner.api.PlanRequest.GroupInput;
import org.understory.planner.api.PlanRequest.GroupingInput;
import org.understory.planner.api.PlanRequest.NodeInput;
import org.understory.planner.api.PlanRequest.TaskInput;
import org.understory.planner.api.PlanRequest.TimeWindowInput;
import org.understory.planner.api.PlanRequest.VolunteerInput;
import org.understory.planner.domain.Effort;
import org.understory.planner.domain.Member;
import org.understory.planner.domain.Skill;
import org.understory.planner.domain.Task;
import org.understory.planner.domain.TimeWindow;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.domain.WorkdayPlan;
import org.understory.planner.graph.Location;
import org.understory.planner.graph.TrailGraph;
import org.understory.planner.graph.WalkMatrix;
import org.understory.planner.schedule.DaySchedule;
import org.understory.planner.schedule.RouteSchedule;
import org.understory.planner.schedule.Units;
import org.understory.planner.service.Grouping.Person;
import org.understory.planner.solver.WorkdaySolver;

public final class ProblemBuilder {

    public static final double DEFAULT_WALKING_SPEED_MPS = 1.2;
    public static final double MAX_SOLVE_SECONDS = 120;
    public static final int DEFAULT_MIN_GROUP_SIZE = 2;
    public static final int DEFAULT_MAX_GROUP_SIZE = 5;
    public static final int MAX_GROUP_SIZE = 50;
    private static final String OBJECTIVE = "prevented_spread";

    private final List<String> problems = new ArrayList<>();

    private ProblemBuilder() {
    }

    public static WorkdayProblem build(PlanRequest request) {
        return new ProblemBuilder().problemFrom(request);
    }

    private WorkdayProblem problemFrom(PlanRequest request) {
        checkSettings(request);
        Set<String> nodeIds = checkGraph(request.graph());
        checkVolunteers(request, nodeIds);
        checkGrouping(request);
        checkTasks(request.tasks(), nodeIds);
        throwIfAnyProblem();

        WalkMatrix matrix = WalkMatrix.build(toTrailGraph(request.graph()), planningNodes(request),
                Objects.requireNonNullElse(request.walkingSpeedMps(), DEFAULT_WALKING_SPEED_MPS));
        List<VolunteerInput> inputs = request.volunteers();
        List<Person> people = IntStream.range(0, inputs.size())
                .mapToObj(i -> toPerson(inputs.get(i), i, request, matrix))
                .toList();
        people.forEach(this::checkCanReachEnd);
        List<GroupInput> given = request.grouping() == null ? null : request.grouping().groups();
        if (given != null) {
            checkGroupsShareEnds(given, people);
        }
        throwIfAnyProblem();

        int minSize = minGroupSize(request.grouping());
        int maxSize = maxGroupSize(request.grouping());
        List<List<WorkGroup>> splits = given != null
                ? List.of(Grouping.given(people, given))
                : Grouping.options(people, minSize, maxSize);
        List<WorkdayProblem.Option> options = splits.stream()
                .map(groups -> option(groups, request.tasks(), matrix))
                .toList();
        Duration timeLimit = request.solveSeconds() == null
                ? WorkdaySolver.DEFAULT_TIME_LIMIT
                : Duration.ofMillis(Math.round(request.solveSeconds() * 1000));
        var grouping = new WorkdayProblem.GroupingSettings(given != null ? "given" : "auto", minSize, maxSize);
        return new WorkdayProblem(matrix, options, grouping, timeLimit);
    }

    private static WorkdayProblem.Option option(List<WorkGroup> groups, List<TaskInput> inputs, WalkMatrix matrix) {
        List<Task> tasks = inputs.stream().map(input -> toTask(input, matrix)).toList();
        var excluded = new LinkedHashMap<Task, UnassignedReason>();
        var candidates = new ArrayList<Task>();
        for (Task task : tasks) {
            exclusionReason(task, groups)
                    .ifPresentOrElse(reason -> excluded.put(task, reason), () -> candidates.add(task));
        }
        return new WorkdayProblem.Option(groups, new WorkdayPlan(groups, candidates), tasks,
                Collections.unmodifiableMap(excluded));
    }

    private static Optional<UnassignedReason> exclusionReason(Task task, List<WorkGroup> groups) {
        List<WorkGroup> qualified = groups.stream().filter(group -> group.isQualifiedFor(task)).toList();
        if (qualified.isEmpty()) {
            return Optional.of(UnassignedReason.NO_QUALIFIED_VOLUNTEER);
        }
        boolean fitsAlone = qualified.stream().anyMatch(group -> aloneIsFeasible(group, task, groups));
        return fitsAlone ? Optional.empty() : Optional.of(UnassignedReason.OUT_OF_REACH);
    }

    private static boolean aloneIsFeasible(WorkGroup group, Task task, List<WorkGroup> groups) {
        return DaySchedule.of(groups.stream()
                .map(other -> RouteSchedule.of(other, other == group ? List.of(task) : List.of()))
                .toList()).isFeasible();
    }

    private static int minGroupSize(GroupingInput grouping) {
        return grouping == null || grouping.minSize() == null ? DEFAULT_MIN_GROUP_SIZE : grouping.minSize();
    }

    private static int maxGroupSize(GroupingInput grouping) {
        return grouping == null || grouping.maxSize() == null ? DEFAULT_MAX_GROUP_SIZE : grouping.maxSize();
    }

    private void checkSettings(PlanRequest request) {
        if (request.objective() != null && !OBJECTIVE.equals(request.objective())) {
            problems.add("objective must be \"%s\" (got \"%s\")".formatted(OBJECTIVE, request.objective()));
        }
        Double solveSeconds = request.solveSeconds();
        if (solveSeconds != null && !(solveSeconds > 0 && solveSeconds <= MAX_SOLVE_SECONDS)) {
            problems.add("solve_seconds must be in (0, %s]".formatted(MAX_SOLVE_SECONDS));
        }
        Double speed = request.walkingSpeedMps();
        if (speed != null && !(speed > 0 && speed <= 3)) {
            problems.add("walking_speed_mps must be in (0, 3]");
        }
        if (request.minutesAvailable() != null && !isPositive(request.minutesAvailable())) {
            problems.add("minutes_available must be positive");
        }
    }

    private Set<String> checkGraph(GraphInput graph) {
        var nodeIds = new HashSet<String>();
        if (graph == null || graph.nodes() == null || graph.nodes().isEmpty()) {
            problems.add("graph.nodes must list at least one trail node");
            return nodeIds;
        }
        for (int i = 0; i < graph.nodes().size(); i++) {
            NodeInput node = graph.nodes().get(i);
            String at = "graph.nodes[%d]".formatted(i);
            if (isBlank(node.id())) {
                problems.add(at + ".id is required");
            } else if (!nodeIds.add(node.id())) {
                problems.add(at + ".id \"%s\" is a duplicate".formatted(node.id()));
            }
            if (!isLonLat(node.lon(), node.lat())) {
                problems.add(at + " needs lon in [-180, 180] and lat in [-90, 90]");
            }
        }
        List<EdgeInput> edges = Objects.requireNonNullElse(graph.edges(), List.of());
        for (int i = 0; i < edges.size(); i++) {
            EdgeInput edge = edges.get(i);
            String at = "graph.edges[%d]".formatted(i);
            requireKnownNode(edge.from(), nodeIds, at + ".from");
            requireKnownNode(edge.to(), nodeIds, at + ".to");
            if (edge.lengthM() == null || !(edge.lengthM() >= 0) || edge.lengthM().isInfinite()) {
                problems.add(at + ".length_m must be a non-negative number of meters");
            }
            if (edge.geometry() != null && !isLineString(edge.geometry())) {
                problems.add(at + ".geometry must be a GeoJSON LineString with at least two [lon, lat] positions");
            }
        }
        if (graph.trailhead() != null) {
            requireKnownNode(graph.trailhead(), nodeIds, "graph.trailhead");
        }
        return nodeIds;
    }

    private void checkVolunteers(PlanRequest request, Set<String> nodeIds) {
        if (request.volunteers() == null || request.volunteers().isEmpty()) {
            problems.add("volunteers must list at least one volunteer");
            return;
        }
        String trailhead = request.graph() == null ? null : request.graph().trailhead();
        var ids = new HashSet<String>();
        for (int i = 0; i < request.volunteers().size(); i++) {
            VolunteerInput volunteer = request.volunteers().get(i);
            String at = "volunteers[%d]".formatted(i);
            if (isBlank(volunteer.id())) {
                problems.add(at + ".id is required");
            } else if (!ids.add(volunteer.id())) {
                problems.add(at + ".id \"%s\" is a duplicate".formatted(volunteer.id()));
            }
            if (volunteer.skills() == null) {
                problems.add(at + ".skills is required (it may be empty)");
            } else {
                for (int s = 0; s < volunteer.skills().size(); s++) {
                    requireKnownSkill(volunteer.skills().get(s), "%s.skills[%d]".formatted(at, s));
                }
            }
            if (volunteer.startNode() == null && trailhead == null) {
                problems.add(at + ".start_node is required when graph.trailhead is not set");
            } else if (volunteer.startNode() != null) {
                requireKnownNode(volunteer.startNode(), nodeIds, at + ".start_node");
            }
            if (volunteer.endNode() != null) {
                requireKnownNode(volunteer.endNode(), nodeIds, at + ".end_node");
            }
            Double minutes = volunteer.minutesAvailable() != null
                    ? volunteer.minutesAvailable()
                    : request.minutesAvailable();
            if (minutes == null) {
                problems.add(at + ".minutes_available is required when the request sets no default");
            } else if (!isPositive(minutes)) {
                problems.add(at + ".minutes_available must be positive");
            }
        }
    }

    private void checkGrouping(PlanRequest request) {
        GroupingInput grouping = request.grouping();
        if (grouping == null) {
            return;
        }
        int minSize = minGroupSize(grouping);
        int maxSize = maxGroupSize(grouping);
        if (!(minSize >= 1 && minSize <= maxSize && maxSize <= MAX_GROUP_SIZE)) {
            problems.add("grouping needs 1 <= min_size <= max_size <= %d".formatted(MAX_GROUP_SIZE));
        }
        List<GroupInput> groups = grouping.groups();
        if (groups == null || request.volunteers() == null) {
            return;
        }
        if (groups.isEmpty()) {
            problems.add("grouping.groups must list at least one group (or be left out)");
            return;
        }
        var volunteerIds = new HashSet<String>();
        request.volunteers().forEach(volunteer -> volunteerIds.add(volunteer.id()));
        var placed = new HashSet<String>();
        var groupIds = new HashSet<String>();
        for (int g = 0; g < groups.size(); g++) {
            GroupInput group = groups.get(g);
            String at = "grouping.groups[%d]".formatted(g);
            if (group.id() != null && (group.id().isBlank() || !groupIds.add(group.id()))) {
                problems.add(at + ".id \"%s\" is blank or a duplicate".formatted(group.id()));
            }
            if (group.volunteerIds() == null || group.volunteerIds().isEmpty()) {
                problems.add(at + ".volunteer_ids must list at least one volunteer");
                continue;
            }
            for (int v = 0; v < group.volunteerIds().size(); v++) {
                String id = group.volunteerIds().get(v);
                if (!volunteerIds.contains(id)) {
                    problems.add("%s.volunteer_ids[%d] refers to unknown volunteer \"%s\"".formatted(at, v, id));
                } else if (!placed.add(id)) {
                    problems.add("%s.volunteer_ids[%d]: volunteer \"%s\" is in more than one group"
                            .formatted(at, v, id));
                }
            }
        }
        volunteerIds.stream().filter(id -> !placed.contains(id)).sorted()
                .forEach(id -> problems.add("grouping.groups: volunteer \"%s\" is in no group".formatted(id)));
    }

    private void checkGroupsShareEnds(List<GroupInput> groups, List<Person> people) {
        var byId = new HashMap<String, Person>();
        people.forEach(person -> byId.put(person.member().id(), person));
        for (int g = 0; g < groups.size(); g++) {
            List<Person> members = groups.get(g).volunteerIds().stream().map(byId::get).toList();
            Person first = members.getFirst();
            if (members.stream().anyMatch(m -> m.start() != first.start() || m.end() != first.end())) {
                problems.add("grouping.groups[%d]: members must share their start_node and end_node".formatted(g));
            }
        }
    }

    private void checkTasks(List<TaskInput> tasks, Set<String> nodeIds) {
        if (tasks == null) {
            problems.add("tasks is required (it may be empty)");
            return;
        }
        var patchIds = new HashSet<String>();
        for (int i = 0; i < tasks.size(); i++) {
            TaskInput task = tasks.get(i);
            String at = "tasks[%d]".formatted(i);
            if (isBlank(task.patchId())) {
                problems.add(at + ".patch_id is required");
            } else if (!patchIds.add(task.patchId())) {
                problems.add(at + ".patch_id \"%s\" is a duplicate".formatted(task.patchId()));
            }
            if (isBlank(task.species())) {
                problems.add(at + ".species is required");
            }
            requireKnownNode(task.nodeId(), nodeIds, at + ".node_id");
            checkEffort(task, at);
            if (task.valueM2() == null || !(task.valueM2() >= 0) || task.valueM2().isInfinite()) {
                problems.add(at + ".value_m2 must be a non-negative number");
            }
            if (task.requiredSkill() != null) {
                requireKnownSkill(task.requiredSkill(), at + ".required_skill");
            }
            TimeWindowInput window = task.timeWindow();
            if (window != null && !(isFinite(window.openMin()) && isFinite(window.closeMin())
                    && window.openMin() >= 0 && window.closeMin() >= window.openMin())) {
                problems.add(at + ".time_window needs 0 <= open_min <= close_min");
            }
        }
    }

    private void checkEffort(TaskInput task, String at) {
        boolean solo = task.workMin() != null;
        boolean shared = task.effortPersonMin() != null;
        if (solo == shared) {
            problems.add(at + " needs exactly one of work_min and effort_person_min");
        } else if (solo) {
            if (!isPositive(task.workMin())) {
                problems.add(at + ".work_min must be positive");
            }
            if (task.accessMin() != null || task.maxWorkers() != null) {
                problems.add(at + ": access_min and max_workers go with effort_person_min, not work_min");
            }
        } else {
            if (!isNonNegative(task.effortPersonMin())) {
                problems.add(at + ".effort_person_min must be a non-negative number");
            }
            if (task.accessMin() != null && !isNonNegative(task.accessMin())) {
                problems.add(at + ".access_min must be a non-negative number");
            }
            if (isNonNegative(task.effortPersonMin()) && !(task.effortPersonMin()
                    + Objects.requireNonNullElse(task.accessMin(), 0.0) > 0)) {
                problems.add(at + ": access_min + effort_person_min must be positive");
            }
            if (task.maxWorkers() != null && task.maxWorkers() < 1) {
                problems.add(at + ".max_workers must be at least 1");
            }
        }
        if (task.dumpsterPersonMin() != null && !isNonNegative(task.dumpsterPersonMin())) {
            problems.add(at + ".dumpster_person_min must be a non-negative number");
        }
    }

    private void checkCanReachEnd(Person person) {
        long walk = person.start().walkSecondsTo(person.end());
        Member member = person.member();
        if (walk == WalkMatrix.UNREACHABLE_SECONDS) {
            problems.add("volunteer \"%s\": no trail connects start node %s to end node %s"
                    .formatted(member.id(), person.start(), person.end()));
        } else if (walk > member.availableSeconds()) {
            problems.add("volunteer \"%s\" needs %.1f min to walk from start to end node but has %.1f min"
                    .formatted(member.id(), walk / 60.0, member.availableSeconds() / 60.0));
        }
    }

    private void throwIfAnyProblem() {
        if (!problems.isEmpty()) {
            throw new InvalidRequestException(problems);
        }
    }

    private void requireKnownNode(String nodeId, Set<String> nodeIds, String field) {
        if (nodeId == null) {
            problems.add(field + " is required");
        } else if (!nodeIds.contains(nodeId)) {
            problems.add(field + " refers to unknown node \"%s\"".formatted(nodeId));
        }
    }

    private void requireKnownSkill(String key, String field) {
        if (Skill.fromKey(key).isEmpty()) {
            problems.add("%s: unknown skill \"%s\" (expected one of %s)".formatted(field, key, Skill.acceptedKeys()));
        }
    }

    private static TrailGraph toTrailGraph(GraphInput input) {
        var builder = TrailGraph.builder();
        var coordinates = new HashMap<String, double[]>();
        for (NodeInput node : input.nodes()) {
            builder.addNode(node.id(), node.lon(), node.lat());
            coordinates.put(node.id(), new double[] {node.lon(), node.lat()});
        }
        for (EdgeInput edge : Objects.requireNonNullElse(input.edges(), List.<EdgeInput>of())) {
            builder.addEdge(edge.from(), edge.to(), edge.lengthM(),
                    interiorVertices(edge, coordinates.get(edge.from()), coordinates.get(edge.to())));
        }
        return builder.build();
    }

    private static List<double[]> interiorVertices(EdgeInput edge, double[] from, double[] to) {
        if (edge.geometry() == null) {
            return List.of();
        }
        List<double[]> drawn = edge.geometry().coordinates();
        List<double[]> interior = drawn.subList(1, drawn.size() - 1).stream()
                .map(position -> new double[] {position[0], position[1]})
                .toList();
        boolean drawnBackwards = squaredDegrees(drawn.getFirst(), to) < squaredDegrees(drawn.getFirst(), from);
        return drawnBackwards ? interior.reversed() : interior;
    }

    private static double squaredDegrees(double[] a, double[] b) {
        double dLon = a[0] - b[0];
        double dLat = a[1] - b[1];
        return dLon * dLon + dLat * dLat;
    }

    private static Set<String> planningNodes(PlanRequest request) {
        var nodes = new LinkedHashSet<String>();
        for (VolunteerInput volunteer : request.volunteers()) {
            String start = startNode(volunteer, request);
            nodes.add(start);
            nodes.add(Objects.requireNonNullElse(volunteer.endNode(), start));
        }
        request.tasks().forEach(task -> nodes.add(task.nodeId()));
        return nodes;
    }

    private static String startNode(VolunteerInput volunteer, PlanRequest request) {
        return Objects.requireNonNullElse(volunteer.startNode(), request.graph().trailhead());
    }

    private static Person toPerson(VolunteerInput input, int index, PlanRequest request, WalkMatrix matrix) {
        Set<Skill> skills = EnumSet.noneOf(Skill.class);
        input.skills().forEach(key -> skills.add(Skill.fromKey(key).orElseThrow()));
        String start = startNode(input, request);
        String end = Objects.requireNonNullElse(input.endNode(), start);
        double minutes = Objects.requireNonNullElse(input.minutesAvailable(), request.minutesAvailable());
        var member = new Member(input.id(), Objects.requireNonNullElse(input.name(), input.id()), skills,
                Units.seconds(minutes));
        return new Person(member, matrix.location(start), matrix.location(end), index);
    }

    private static Task toTask(TaskInput input, WalkMatrix matrix) {
        Skill skill = input.requiredSkill() == null ? null : Skill.fromKey(input.requiredSkill()).orElseThrow();
        TimeWindowInput window = input.timeWindow();
        Location location = matrix.location(input.nodeId());
        long dumpster = Units.seconds(Objects.requireNonNullElse(input.dumpsterPersonMin(), 0.0));
        Effort effort = input.workMin() != null
                ? new Effort(0, Units.seconds(input.workMin()), 1, dumpster)
                : new Effort(Units.seconds(Objects.requireNonNullElse(input.accessMin(), 0.0)),
                        Units.seconds(input.effortPersonMin()), Objects.requireNonNullElse(input.maxWorkers(), 1),
                        dumpster);
        return new Task(input.patchId(), input.species(), location, effort, input.valueM2(), skill, window == null
                ? null
                : new TimeWindow(Units.seconds(window.openMin()), Units.seconds(window.closeMin())));
    }

    private static boolean isLineString(GeoJsonLineString geometry) {
        return GeoJsonLineString.TYPE.equals(geometry.type())
                && geometry.coordinates() != null
                && geometry.coordinates().size() >= 2
                && geometry.coordinates().stream()
                        .allMatch(position -> position != null && position.length >= 2
                                && isLonLat(position[0], position[1]));
    }

    private static boolean isLonLat(Double lon, Double lat) {
        return lon != null && lat != null && Math.abs(lon) <= 180 && Math.abs(lat) <= 90;
    }

    private static boolean isPositive(Double value) {
        return isFinite(value) && value > 0;
    }

    private static boolean isNonNegative(Double value) {
        return isFinite(value) && value >= 0;
    }

    private static boolean isFinite(Double value) {
        return value != null && Double.isFinite(value);
    }

    private static boolean isBlank(String value) {
        return value == null || value.isBlank();
    }
}

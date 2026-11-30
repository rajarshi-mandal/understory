package org.understory.planner.service;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import ai.timefold.solver.core.api.score.buildin.hardmediumsoftlong.HardMediumSoftLongScore;

import org.understory.planner.api.GeoJsonLineString;
import org.understory.planner.api.PlanResponse;
import org.understory.planner.api.PlanResponse.BaselinePlan;
import org.understory.planner.api.PlanResponse.BaselineRoute;
import org.understory.planner.api.PlanResponse.Day;
import org.understory.planner.api.PlanResponse.Grouping;
import org.understory.planner.api.PlanResponse.GroupingOption;
import org.understory.planner.api.PlanResponse.Metrics;
import org.understory.planner.api.PlanResponse.Route;
import org.understory.planner.api.PlanResponse.RouteMember;
import org.understory.planner.api.PlanResponse.SiteEnd;
import org.understory.planner.api.PlanResponse.SolverStats;
import org.understory.planner.api.PlanResponse.Stop;
import org.understory.planner.api.PlanResponse.UnassignedTask;
import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.graph.Location;
import org.understory.planner.graph.WalkMatrix;
import org.understory.planner.schedule.DaySchedule;
import org.understory.planner.schedule.PlanTotals;
import org.understory.planner.schedule.RouteSchedule;
import org.understory.planner.schedule.Site;
import org.understory.planner.schedule.Units;

final class ResponseBuilder {

    private ResponseBuilder() {
    }

    static PlanResponse build(WorkdayProblem problem, PlanningService.Solved best, List<PlanningService.Solved> all) {
        List<RouteSchedule> routes = best.outcome().routes();
        DaySchedule day = DaySchedule.of(routes);
        List<String> selected = routes.stream().flatMap(route -> patchIds(route).stream()).toList();
        PlanTotals totals = PlanTotals.of(day);
        var baselineTotals = new LinkedHashMap<String, PlanTotals>();
        var baselineDetail = new LinkedHashMap<String, BaselinePlan>();
        best.baselines().forEach((name, plan) -> {
            baselineTotals.put(name, PlanTotals.of(plan));
            baselineDetail.put(name, baselinePlan(plan));
        });
        HardMediumSoftLongScore score = best.outcome().score();
        var solver = new SolverStats(score.toString(), score.isFeasible(), best.option().plan().getTasks().size(),
                problem.timeLimit().toMillis() / 1000.0, best.outcome().searchTime().toMillis(),
                best.outcome().warmStart(), best.outcome().fallback());
        return new PlanResponse(
                selected,
                routes.stream().map(route -> route(route, problem.walkMatrix())).toList(),
                day(day, problem.grouping(), best, all),
                unassigned(best.option(), Set.copyOf(selected)),
                new Metrics(totals.valueM2(), null, totals, baselineTotals, baselineDetail, solver));
    }

    private static Day day(DaySchedule day, WorkdayProblem.GroupingSettings settings, PlanningService.Solved best,
            List<PlanningService.Solved> all) {
        List<SiteEnd> sites = day.sites().stream().map(ResponseBuilder::siteEnd).toList();
        List<GroupingOption> options = all.stream().map(solved -> {
            DaySchedule planned = DaySchedule.of(solved.outcome().routes());
            return new GroupingOption(
                    solved.option().groups().stream().map(WorkGroup::size).toList(),
                    planned.isFeasible(),
                    Units.round(planned.valueM2(), 1),
                    Units.minutes(planned.endSecond()),
                    Units.minutes(planned.personSecondsOnSite()),
                    solved == best);
        }).toList();
        return new Day(Units.minutes(day.endSecond()), day.people(), day.routes().size(), sites,
                new Grouping(settings.source(), settings.minSize(), settings.maxSize(), options));
    }

    private static SiteEnd siteEnd(Site site) {
        return new SiteEnd(site.pile().nodeId(), site.people(), Units.minutes(site.lastReturnSecond()),
                Units.minutes(site.loadingSeconds()), Units.minutes(site.loadingPersonSeconds()),
                Units.minutes(site.endSecond()), Units.minutes(site.budgetSeconds()));
    }

    private static BaselinePlan baselinePlan(List<RouteSchedule> routes) {
        List<BaselineRoute> perGroup = routes.stream()
                .map(route -> new BaselineRoute(route.group().getId(), patchIds(route)))
                .toList();
        return new BaselinePlan(perGroup.stream().flatMap(route -> route.patchIds().stream()).toList(), perGroup);
    }

    private static List<String> patchIds(RouteSchedule route) {
        return route.tasks().stream().map(Task::getPatchId).toList();
    }

    private static Route route(RouteSchedule route, WalkMatrix matrix) {
        WorkGroup group = route.group();
        return new Route(
                group.getId(),
                group.getName(),
                group.getMembers().stream().map(member -> new RouteMember(member.id(), member.name())).toList(),
                group.getStart().nodeId(),
                group.getEnd().nodeId(),
                Units.minutes(group.getAvailableSeconds()),
                route.visits().stream().map(ResponseBuilder::stop).toList(),
                Units.minutes(route.returnSecond()),
                path(route, matrix),
                PlanTotals.of(route));
    }

    private static Stop stop(RouteSchedule.Visit visit) {
        Task task = visit.task();
        return new Stop(
                task.getPatchId(),
                task.getSpecies(),
                task.getLocation().nodeId(),
                Units.minutes(visit.arrivalSecond()),
                Units.minutes(visit.startSecond()),
                Units.minutes(visit.workSeconds()),
                Units.minutes(visit.departureSecond()),
                task.getValueM2(),
                Units.minutes(task.getEffort().accessSeconds()),
                Units.minutes(task.getEffort().effortSeconds()),
                visit.workers());
    }

    private static GeoJsonLineString path(RouteSchedule route, WalkMatrix matrix) {
        var waypoints = new ArrayList<Location>();
        waypoints.add(route.group().getStart());
        route.tasks().forEach(task -> waypoints.add(task.getLocation()));
        waypoints.add(route.group().getEnd());
        var coordinates = new ArrayList<double[]>();
        for (int i = 1; i < waypoints.size(); i++) {
            for (double[] point : matrix.legCoordinates(waypoints.get(i - 1), waypoints.get(i))) {
                if (coordinates.isEmpty() || !Arrays.equals(coordinates.getLast(), point)) {
                    coordinates.add(point);
                }
            }
        }
        return coordinates.size() < 2 ? null : GeoJsonLineString.of(coordinates);
    }

    private static List<UnassignedTask> unassigned(WorkdayProblem.Option option, Set<String> selected) {
        Map<Task, UnassignedReason> excluded = option.excluded();
        return option.allTasks().stream()
                .filter(task -> !selected.contains(task.getPatchId()))
                .map(task -> new UnassignedTask(task.getPatchId(), task.getSpecies(), task.getValueM2(),
                        excluded.getOrDefault(task, UnassignedReason.NOT_SELECTED).key()))
                .toList();
    }
}

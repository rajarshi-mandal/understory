package org.understory.planner.schedule;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;

import org.understory.planner.graph.Location;

public record DaySchedule(List<RouteSchedule> routes, List<Site> sites) {

    public static DaySchedule of(List<RouteSchedule> routes) {
        var byPile = new LinkedHashMap<Location, List<RouteSchedule>>();
        for (RouteSchedule route : routes) {
            byPile.computeIfAbsent(route.group().getEnd(), pile -> new ArrayList<>()).add(route);
        }
        return new DaySchedule(List.copyOf(routes), byPile.entrySet().stream()
                .map(entry -> Site.ofRoutes(entry.getKey(), entry.getValue()))
                .toList());
    }

    public boolean isFeasible() {
        return routes.stream().allMatch(RouteSchedule::isFeasible)
                && sites.stream().allMatch(site -> site.overrunSeconds() == 0);
    }

    public int people() {
        return sites.stream().mapToInt(Site::people).sum();
    }

    public long endSecond() {
        return sites.stream().mapToLong(Site::endSecond).max().orElse(0);
    }

    public double valueM2() {
        return routes.stream().mapToDouble(RouteSchedule::valueM2).sum();
    }

    public long valueCm2() {
        return routes.stream().mapToLong(RouteSchedule::valueCm2).sum();
    }

    public long personSecondsOnSite() {
        return sites.stream().mapToLong(Site::personSeconds).sum();
    }

    public long walkPersonSeconds() {
        return routes.stream().mapToLong(route -> route.group().size() * route.walkSeconds()).sum();
    }

    public long softPenalty() {
        return personSecondsOnSite() + walkPersonSeconds();
    }

    public long idlePersonSeconds() {
        long busy = routes.stream().mapToLong(RouteSchedule::busyPersonSeconds).sum();
        long loading = sites.stream().mapToLong(site -> site.people() * site.loadingSeconds()).sum();
        return personSecondsOnSite() - busy - loading;
    }
}

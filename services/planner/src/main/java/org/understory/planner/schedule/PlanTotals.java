package org.understory.planner.schedule;

import java.util.List;

public record PlanTotals(double valueM2, int tasksAssigned, double workMin, double effortPersonMin, double walkMin,
        double waitMin, double walkM, double loadingMin, double endMin, double personMinOnSite, double idlePersonMin,
        double utilization) {

    public static PlanTotals of(List<RouteSchedule> routes) {
        return of(DaySchedule.of(routes));
    }

    public static PlanTotals of(DaySchedule day) {
        List<RouteSchedule> routes = day.routes();
        long loadingSeconds = day.sites().stream().mapToLong(Site::loadingSeconds).max().orElse(0);
        return totals(routes, day.valueM2(), loadingSeconds, day.endSecond(), day.personSecondsOnSite(),
                day.idlePersonSeconds());
    }

    public static PlanTotals of(RouteSchedule route) {
        long onSite = route.group().size() * route.returnSecond();
        return totals(List.of(route), route.valueM2(), 0, route.returnSecond(), onSite,
                onSite - route.busyPersonSeconds());
    }

    private static PlanTotals totals(List<RouteSchedule> routes, double valueM2, long loadingSeconds, long endSecond,
            long personSecondsOnSite, long idlePersonSeconds) {
        long effortSeconds = routes.stream().mapToLong(RouteSchedule::effortSeconds).sum();
        return new PlanTotals(
                Units.round(valueM2, 1),
                routes.stream().mapToInt(route -> route.visits().size()).sum(),
                Units.minutes(routes.stream().mapToLong(RouteSchedule::workSeconds).sum()),
                Units.minutes(effortSeconds),
                Units.minutes(routes.stream().mapToLong(RouteSchedule::walkSeconds).sum()),
                Units.minutes(routes.stream().mapToLong(RouteSchedule::waitSeconds).sum()),
                Units.round(routes.stream().mapToDouble(RouteSchedule::walkMeters).sum(), 0),
                Units.minutes(loadingSeconds),
                Units.minutes(endSecond),
                Units.minutes(personSecondsOnSite),
                Units.minutes(idlePersonSeconds),
                Units.round(personSecondsOnSite == 0 ? 0 : (double) effortSeconds / personSecondsOnSite, 3));
    }
}

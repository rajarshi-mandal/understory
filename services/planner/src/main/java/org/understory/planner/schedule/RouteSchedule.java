package org.understory.planner.schedule;

import java.util.ArrayList;
import java.util.List;

import org.understory.planner.domain.Task;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.graph.Location;

public record RouteSchedule(WorkGroup group, List<Visit> visits, long returnSecond, long walkSeconds,
        double walkMeters) {

    public record Visit(Task task, long arrivalSecond, long startSecond, long departureSecond, int workers) {

        public long workSeconds() {
            return departureSecond - startSecond;
        }

        public long removalSeconds() {
            return workSeconds() - task.getEffort().accessSeconds();
        }
    }

    public static RouteSchedule of(WorkGroup group, List<Task> tasks) {
        int size = group.size();
        var visits = new ArrayList<Visit>(tasks.size());
        Location at = group.getStart();
        long clock = 0;
        long walkSeconds = 0;
        double walkMeters = 0;
        for (Task task : tasks) {
            long leg = at.walkSecondsTo(task.getLocation());
            walkSeconds += leg;
            walkMeters += at.walkMetersTo(task.getLocation());
            long arrival = clock + leg;
            clock = task.departureSecondFor(arrival, size);
            visits.add(new Visit(task, arrival, task.startSecondFor(arrival), clock, task.workersFrom(size)));
            at = task.getLocation();
        }
        long homeLeg = at.walkSecondsTo(group.getEnd());
        return new RouteSchedule(group, List.copyOf(visits), clock + homeLeg, walkSeconds + homeLeg,
                walkMeters + at.walkMetersTo(group.getEnd()));
    }

    public List<Task> tasks() {
        return visits.stream().map(Visit::task).toList();
    }

    public long workSeconds() {
        return visits.stream().mapToLong(Visit::workSeconds).sum();
    }

    public long effortSeconds() {
        return visits.stream().mapToLong(visit -> visit.task().getEffort().effortSeconds()).sum();
    }

    public long dumpsterSeconds() {
        return visits.stream().mapToLong(visit -> visit.task().getEffort().dumpsterSeconds()).sum();
    }

    public long waitSeconds() {
        return visits.stream().mapToLong(visit -> visit.startSecond() - visit.arrivalSecond()).sum();
    }

    public long busyPersonSeconds() {
        int size = group.size();
        long busy = size * walkSeconds;
        for (Visit visit : visits) {
            busy += size * visit.task().getEffort().accessSeconds() + visit.workers() * visit.removalSeconds();
        }
        return busy;
    }

    public double valueM2() {
        return visits.stream().mapToDouble(visit -> visit.task().getValueM2()).sum();
    }

    public long valueCm2() {
        return visits.stream().mapToLong(visit -> visit.task().getValueCm2()).sum();
    }

    public boolean isFeasible() {
        return returnSecond <= group.getAvailableSeconds()
                && visits.stream().allMatch(visit -> group.isQualifiedFor(visit.task())
                        && visit.task().lateSecondsFor(visit.departureSecond()) == 0);
    }
}

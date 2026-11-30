package org.understory.planner.service;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.IntStream;

import org.understory.planner.api.PlanRequest.GroupInput;
import org.understory.planner.domain.Member;
import org.understory.planner.domain.Skill;
import org.understory.planner.domain.WorkGroup;
import org.understory.planner.graph.Location;

final class Grouping {

    static final int MAX_OPTIONS = 64;

    record Person(Member member, Location start, Location end, int index) {
    }

    private Grouping() {
    }

    static List<List<WorkGroup>> options(List<Person> people, int minSize, int maxSize) {
        var pools = new LinkedHashMap<List<Location>, List<Person>>();
        for (Person person : people) {
            pools.computeIfAbsent(List.of(person.start(), person.end()), key -> new ArrayList<>()).add(person);
        }
        List<List<Integer>> counts = pools.values().stream()
                .map(pool -> counts(pool.size(), minSize, maxSize))
                .toList();
        List<List<Integer>> combinations = combinations(counts);
        if (combinations.size() > MAX_OPTIONS) {
            combinations = combinations(counts.stream().map(Grouping::extremesAndMiddle).toList());
        }
        if (combinations.size() > MAX_OPTIONS) {
            combinations = combinations(counts.stream().map(c -> List.of(c.get(c.size() / 2))).toList());
        }
        var pooled = List.copyOf(pools.values());
        return combinations.stream().map(combination -> deal(pooled, combination)).toList();
    }

    static List<Integer> counts(int n, int minSize, int maxSize) {
        if (n < minSize) {
            return List.of(1);
        }
        int fewest = Math.ceilDiv(n, maxSize);
        int most = n / minSize;
        return fewest > most ? List.of(fewest) : IntStream.rangeClosed(fewest, most).boxed().toList();
    }

    static List<WorkGroup> given(List<Person> people, List<GroupInput> groups) {
        var byId = new LinkedHashMap<String, Person>();
        people.forEach(person -> byId.put(person.member().id(), person));
        var result = new ArrayList<WorkGroup>(groups.size());
        for (int g = 0; g < groups.size(); g++) {
            GroupInput input = groups.get(g);
            List<Person> members = input.volunteerIds().stream().map(byId::get).toList();
            result.add(group(input.id() == null ? defaultId(g) : input.id(),
                    input.name() == null ? defaultName(g) : input.name(), members));
        }
        return result;
    }

    private static List<WorkGroup> deal(List<List<Person>> pools, List<Integer> counts) {
        var groups = new ArrayList<WorkGroup>();
        for (int p = 0; p < pools.size(); p++) {
            int count = counts.get(p);
            List<Person> order = pools.get(p).stream()
                    .sorted(Comparator.comparing((Person person) -> !person.member().has(Skill.HERBICIDE_LICENSED))
                            .thenComparingInt(Person::index))
                    .toList();
            List<List<Person>> buckets = IntStream.range(0, count).mapToObj(b -> new ArrayList<Person>())
                    .map(bucket -> (List<Person>) bucket).toList();
            for (int i = 0; i < order.size(); i++) {
                buckets.get(i % count).add(order.get(i));
            }
            for (List<Person> bucket : buckets) {
                bucket.sort(Comparator.comparingInt(Person::index));
                int g = groups.size();
                groups.add(group(defaultId(g), defaultName(g), bucket));
            }
        }
        return groups;
    }

    private static WorkGroup group(String id, String name, List<Person> members) {
        Person first = members.getFirst();
        return new WorkGroup(id, name, members.stream().map(Person::member).toList(), first.start(), first.end());
    }

    private static String defaultId(int g) {
        return "g" + (g + 1);
    }

    private static String defaultName(int g) {
        return "Group " + (g < 26 ? String.valueOf((char) ('A' + g)) : String.valueOf(g + 1));
    }

    private static List<Integer> extremesAndMiddle(List<Integer> counts) {
        return counts.size() <= 3
                ? counts
                : List.of(counts.getFirst(), counts.get(counts.size() / 2), counts.getLast());
    }

    private static List<List<Integer>> combinations(List<List<Integer>> perPool) {
        List<List<Integer>> result = List.of(List.of());
        for (List<Integer> choices : perPool) {
            var next = new ArrayList<List<Integer>>();
            for (List<Integer> prefix : result) {
                for (int choice : choices) {
                    var extended = new ArrayList<>(prefix);
                    extended.add(choice);
                    next.add(List.copyOf(extended));
                }
            }
            result = next;
        }
        return result;
    }
}

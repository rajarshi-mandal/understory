package org.understory.planner;

import java.io.IOException;
import java.io.PrintStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import com.fasterxml.jackson.databind.ObjectWriter;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.understory.planner.api.InvalidRequestException;
import org.understory.planner.api.Json;
import org.understory.planner.api.PlanRequest;
import org.understory.planner.http.PlannerServer;
import org.understory.planner.service.PlanningService;

public final class PlannerMain {

    private static final Logger LOG = LoggerFactory.getLogger(PlannerMain.class);
    private static final int DEFAULT_PORT = 8090;

    private static final String USAGE = """
            Understory workday planner %s (Timefold Solver %s)

            Usage:
              planner [serve] [--port N]       Start the HTTP service (port: --port, else $PORT, else %d)
              planner solve REQUEST.json       Solve a PlanRequest file; print the PlanResponse on stdout
            """.formatted(BuildInfo.version(), BuildInfo.timefoldVersion(), DEFAULT_PORT);

    private PlannerMain() {
    }

    public static void main(String[] args) throws IOException {
        CommandLine commandLine;
        try {
            commandLine = CommandLine.parse(args);
            switch (commandLine.command()) {
                case "serve" -> serve(commandLine);
                case "solve" -> solve(commandLine);
                case "help", "--help", "-h" -> System.out.print(USAGE);
                default -> throw new UsageException("Unknown command: " + commandLine.command());
            }
        } catch (UsageException e) {
            System.err.println(e.getMessage());
            System.err.print(USAGE);
            System.exit(2);
        } catch (InvalidRequestException e) {
            e.problems().forEach(problem -> System.err.println("invalid request: " + problem));
            System.exit(1);
        }
    }

    private static void serve(CommandLine commandLine) throws IOException {
        commandLine.allow(Set.of("port"), 0);
        String port = commandLine.option("port", System.getenv().getOrDefault("PORT", String.valueOf(DEFAULT_PORT)));
        PlannerServer server = PlannerServer.start(parseInt(port, "port"), new PlanningService());
        Runtime.getRuntime().addShutdownHook(new Thread(server::close, "planner-shutdown"));
        LOG.info("Understory planner {} listening on http://localhost:{} (GET /health, POST /solve)",
                BuildInfo.version(), server.port());
    }

    private static void solve(CommandLine commandLine) throws IOException {
        commandLine.allow(Set.of(), 1);
        PlanRequest request = Json.mapper().readValue(Files.readAllBytes(Path.of(commandLine.positional(0))),
                PlanRequest.class);
        printJson(new PlanningService().plan(request), System.out);
    }

    private static int parseInt(String text, String what) {
        try {
            return Integer.parseInt(text);
        } catch (NumberFormatException e) {
            throw new UsageException("%s must be a whole number (got \"%s\")".formatted(what, text));
        }
    }

    private static void printJson(Object value, PrintStream out) throws IOException {
        ObjectWriter writer = Json.mapper().writerWithDefaultPrettyPrinter();
        out.println(writer.writeValueAsString(value));
    }

    private record CommandLine(String command, List<String> positionals, Map<String, String> options) {

        static CommandLine parse(String[] args) {
            var positionals = new ArrayList<String>();
            var options = new HashMap<String, String>();
            for (int i = 0; i < args.length; i++) {
                if (args[i].startsWith("--") && !args[i].equals("--help")) {
                    if (i + 1 == args.length) {
                        throw new UsageException("Missing value for " + args[i]);
                    }
                    options.put(args[i].substring(2), args[++i]);
                } else {
                    positionals.add(args[i]);
                }
            }
            String command = positionals.isEmpty() ? "serve" : positionals.removeFirst();
            return new CommandLine(command, positionals, options);
        }

        void allow(Set<String> optionNames, int positionalCount) {
            for (String name : options.keySet()) {
                if (!optionNames.contains(name)) {
                    throw new UsageException("Unknown option --%s for %s".formatted(name, command));
                }
            }
            if (positionals.size() != positionalCount) {
                throw new UsageException("%s expects %d argument(s)".formatted(command, positionalCount));
            }
        }

        String positional(int index) {
            return positionals.get(index);
        }

        String option(String name, String fallback) {
            return options.getOrDefault(name, fallback);
        }
    }

    private static final class UsageException extends RuntimeException {

        UsageException(String message) {
            super(message);
        }
    }
}

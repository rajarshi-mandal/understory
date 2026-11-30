package org.understory.planner.http;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Executors;
import java.util.concurrent.Semaphore;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonMappingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.understory.planner.BuildInfo;
import org.understory.planner.api.InvalidRequestException;
import org.understory.planner.api.Json;
import org.understory.planner.api.PlanRequest;
import org.understory.planner.service.PlanningService;

public final class PlannerServer implements AutoCloseable {

    private static final Logger LOG = LoggerFactory.getLogger(PlannerServer.class);
    private static final int MAX_BODY_BYTES = 16 * 1024 * 1024;

    private record ErrorBody(String error, String message, List<String> problems) {
    }

    private final HttpServer server;
    private final PlanningService planner;
    private final ObjectMapper json = Json.mapper();
    private final Semaphore solveSlots = new Semaphore(Runtime.getRuntime().availableProcessors());

    private PlannerServer(HttpServer server, PlanningService planner) {
        this.server = server;
        this.planner = planner;
    }

    public static PlannerServer start(int port, PlanningService planner) throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress(port), 0);
        var plannerServer = new PlannerServer(server, planner);
        server.createContext("/", plannerServer::handle);
        server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        server.start();
        return plannerServer;
    }

    public int port() {
        return server.getAddress().getPort();
    }

    @Override
    public void close() {
        server.stop(0);
    }

    private void handle(HttpExchange exchange) throws IOException {
        long startNanos = System.nanoTime();
        String path = exchange.getRequestURI().getPath();
        int status;
        try (exchange) {
            status = switch (path) {
                case "/health" -> health(exchange);
                case "/solve" -> solve(exchange);
                default -> send(exchange, 404,
                        new ErrorBody("not_found", "No such endpoint; use GET /health or POST /solve", List.of()));
            };
        } catch (RuntimeException e) {
            LOG.error("Unexpected failure handling {} {}", exchange.getRequestMethod(), path, e);
            status = send(exchange, 500, new ErrorBody("internal_error", e.toString(), List.of()));
        }
        LOG.info("{} {} -> {} in {} ms", exchange.getRequestMethod(), path, status,
                (System.nanoTime() - startNanos) / 1_000_000);
    }

    private int health(HttpExchange exchange) throws IOException {
        if (!"GET".equals(exchange.getRequestMethod())) {
            return methodNotAllowed(exchange, "GET");
        }
        return send(exchange, 200, Map.of(
                "status", "ok",
                "service", "understory-planner",
                "version", BuildInfo.version(),
                "timefold_solver", BuildInfo.timefoldVersion()));
    }

    private int solve(HttpExchange exchange) throws IOException {
        if (!"POST".equals(exchange.getRequestMethod())) {
            return methodNotAllowed(exchange, "POST");
        }
        byte[] body = exchange.getRequestBody().readNBytes(MAX_BODY_BYTES + 1);
        if (body.length > MAX_BODY_BYTES) {
            return send(exchange, 413, new ErrorBody("too_large",
                    "Request body exceeds %d bytes".formatted(MAX_BODY_BYTES), List.of()));
        }
        PlanRequest request;
        try {
            request = json.readValue(body, PlanRequest.class);
        } catch (JsonProcessingException e) {
            return send(exchange, 400, new ErrorBody("invalid_json", describe(e), List.of()));
        }
        if (request == null) {
            return send(exchange, 400, new ErrorBody("invalid_json", "Body must be a PlanRequest object", List.of()));
        }
        solveSlots.acquireUninterruptibly();
        try {
            return send(exchange, 200, planner.plan(request));
        } catch (InvalidRequestException e) {
            return send(exchange, 400, new ErrorBody("invalid_request", "The request cannot be planned as given",
                    e.problems()));
        } finally {
            solveSlots.release();
        }
    }

    private int methodNotAllowed(HttpExchange exchange, String allowed) throws IOException {
        exchange.getResponseHeaders().set("Allow", allowed);
        return send(exchange, 405, new ErrorBody("method_not_allowed", "Use " + allowed, List.of()));
    }

    private int send(HttpExchange exchange, int status, Object body) throws IOException {
        byte[] bytes = json.writeValueAsBytes(body);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        exchange.sendResponseHeaders(status, bytes.length);
        exchange.getResponseBody().write(bytes);
        return status;
    }

    private static String describe(JsonProcessingException e) {
        if (!(e instanceof JsonMappingException mapping) || mapping.getPath().isEmpty()) {
            return e.getOriginalMessage();
        }
        var path = new StringBuilder();
        for (JsonMappingException.Reference reference : mapping.getPath()) {
            if (reference.getFieldName() != null) {
                path.append(path.isEmpty() ? "" : ".").append(reference.getFieldName());
            } else {
                path.append('[').append(reference.getIndex()).append(']');
            }
        }
        return "%s: %s".formatted(path, e.getOriginalMessage());
    }
}

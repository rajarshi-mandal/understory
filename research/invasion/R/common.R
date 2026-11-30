suppressPackageStartupMessages({
  library(dplyr)
  library(readr)
})

ROOT <- normalizePath(file.path(INVASION_DIR, "../.."))
PROCESSED <- file.path(ROOT, "data/processed/regional")
FITS <- file.path(PROCESSED, "fits")
RESULTS <- file.path(ROOT, "research/invasion/results")
FIGURES <- file.path(ROOT, "research/invasion/figures")
STAN_FILE <- file.path(ROOT, "research/invasion/stan/slf_hazard.stan")

FIRST_YEAR <- 2021
BACKTEST_YEAR <- 2026
FORECAST_YEAR <- 2027
DIST_CAP_KM <- 250
SEED <- 20261012

FULL <- c("nbr", "dist", "rail", "highway", "host", "effort", "popdens", "inat")
MODELS <- list(full = list(covariates = FULL, spatial = TRUE))
UNSCALED <- "inat"

CHART <- list(
  surface = "#F4F1EA",
  grid = "#E3DFD4",
  text = "#1B1D1A",
  text_secondary = "#585854",
  text_muted = "#6B6A66",
  series = c(full = "#0B6C45"),
  infested = "#111111",
  risk = c("#FD7F7F", "#F64855", "#D7243C", "#B30029", "#8A011E")
)

load_panel <- function() {
  towns <- read_csv(file.path(PROCESSED, "towns.csv"), show_col_types = FALSE)
  static <- read_csv(file.path(PROCESSED, "town_covariates.csv"), show_col_types = FALSE)
  read_csv(file.path(PROCESSED, "panel.csv"), show_col_types = FALSE) |>
    left_join(select(towns, idx, town, county, slf_year_listed, slf_status), by = "idx") |>
    left_join(select(static, idx, host_logit, log_effort, log_popdens), by = "idx") |>
    mutate(
      nbr = log1p(nbr_infested),
      dist = log(coalesce(dist_nearest_km, DIST_CAP_KM)),
      rail = log1p(rail_pressure),
      highway = log1p(highway_pressure),
      host = host_logit,
      effort = log_effort,
      popdens = log_popdens,
      inat = log1p(inat_prior)
    )
}

design_matrices <- function(train, new, covariates) {
  centre <- vapply(covariates, \(v) if (v %in% UNSCALED) 0 else mean(train[[v]]), numeric(1))
  scale <- vapply(covariates, \(v) if (v %in% UNSCALED) 1 else sd(train[[v]]), numeric(1))
  to_matrix <- \(d) sweep(sweep(as.matrix(d[, covariates]), 2, centre), 2, scale, "/")
  list(X = to_matrix(train), X_new = to_matrix(new), centre = centre, scale = scale)
}

icar_scale <- function(node1, node2, n) {
  adjacency <- matrix(0, n, n)
  adjacency[cbind(c(node1, node2), c(node2, node1))] <- 1
  precision <- diag(rowSums(adjacency)) - adjacency
  covariance <- solve(precision + diag(sqrt(.Machine$double.eps) * max(diag(precision)), n))
  ones <- matrix(1, 1, n)
  constrained <- covariance - covariance %*% t(ones) %*% solve(ones %*% covariance %*% t(ones)) %*% ones %*% covariance
  exp(mean(log(diag(constrained))))
}

fit_path <- function(fit_name) file.path(FITS, paste0(fit_name, ".rds"))

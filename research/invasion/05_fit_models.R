INVASION_DIR <- dirname(normalizePath(sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))))
source(file.path(INVASION_DIR, "R/common.R"))
suppressPackageStartupMessages({
  library(cmdstanr)
  library(posterior)
})

panel <- load_panel()
edges <- read_csv(file.path(PROCESSED, "town_edges.csv"), show_col_types = FALSE)
n_towns <- n_distinct(panel$idx)
scale_icar <- icar_scale(edges$i, edges$j, n_towns)
dir.create(FITS, recursive = TRUE, showWarnings = FALSE)
model <- cmdstan_model(STAN_FILE, dir = FITS)

fit_hazard <- function(fit_name, last_train_year) {
  covariates <- MODELS$full$covariates
  train <- filter(panel, at_risk, year >= FIRST_YEAR, year <= last_train_year)
  new <- filter(panel, at_risk, year == last_train_year + 1)
  design <- design_matrices(train, new, covariates)
  data <- list(
    N = nrow(train), K = length(covariates), T = last_train_year - FIRST_YEAR + 1L, J = n_towns,
    X = design$X, y = as.integer(train$y), year = train$year - FIRST_YEAR + 1L, town = train$idx,
    beta_sd = rep(1, length(covariates)),
    E = nrow(edges), node1 = edges$i, node2 = edges$j, icar_scale = scale_icar,
    N_new = nrow(new), X_new = design$X_new, town_new = new$idx
  )
  fit <- model$sample(
    data = data, chains = 4, parallel_chains = 4, iter_warmup = 1000, iter_sampling = 1000,
    adapt_delta = 0.95, seed = SEED, refresh = 0, show_messages = FALSE
  )
  saveRDS(list(
    p_new = fit$draws("p_new", format = "matrix"),
    n_new_listed = as.vector(fit$draws("n_new_listed", format = "matrix")),
    new = select(new, idx, town, year, y, nbr_infested, dist_nearest_km, inat_prior)
  ), fit_path(fit_name))
  message(sprintf("%s: %d rows, %d events", fit_name, nrow(train), sum(train$y)))
}

fit_hazard("backtest_full", BACKTEST_YEAR - 1)
fit_hazard("forecast_full", FORECAST_YEAR - 1)

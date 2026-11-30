functions {
  real icar_normal_lpdf(vector phi, array[] int node1, array[] int node2) {
    return -0.5 * dot_self(phi[node1] - phi[node2])
           + normal_lpdf(sum(phi) | 0, 0.001 * rows(phi));
  }
}
data {
  int<lower=1> N;
  int<lower=1> K;
  int<lower=2> T;
  int<lower=1> J;
  matrix[N, K] X;
  array[N] int<lower=0, upper=1> y;
  array[N] int<lower=1, upper=T> year;
  array[N] int<lower=1, upper=J> town;
  vector<lower=0>[K] beta_sd;
  int<lower=0> E;
  array[E] int<lower=1, upper=J> node1;
  array[E] int<lower=1, upper=J> node2;
  real<lower=0> icar_scale;
  int<lower=0> N_new;
  matrix[N_new, K] X_new;
  array[N_new] int<lower=1, upper=J> town_new;
}
parameters {
  real alpha_first;
  vector[T - 1] alpha_step;
  real<lower=0> sigma_alpha;
  vector[K] beta;
  real<lower=0> sigma_u;
  real<lower=0, upper=1> rho;
  vector[J] theta;
  vector[J] phi;
}
transformed parameters {
  vector[T] alpha = alpha_first + sigma_alpha * append_row(0, cumulative_sum(alpha_step));
  vector[J] u = sigma_u * (sqrt(rho / icar_scale) * phi + sqrt(1 - rho) * theta);
}
model {
  y ~ bernoulli_logit_glm(X, alpha[year] + u[town], beta);
  alpha_first ~ normal(-4, 2);
  alpha_step ~ std_normal();
  sigma_alpha ~ normal(0, 1);
  beta ~ normal(0, beta_sd);
  sigma_u ~ normal(0, 1);
  rho ~ beta(0.5, 0.5);
  theta ~ std_normal();
  phi ~ icar_normal(node1, node2);
}
generated quantities {
  real alpha_new = alpha[T] + sigma_alpha * normal_rng(0, 1);
  vector[N_new] p_new = inv_logit(alpha_new + X_new * beta + u[town_new]);
  int n_new_listed = sum(bernoulli_rng(p_new));
}

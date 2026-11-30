from __future__ import annotations

import torch
import torch.nn.functional as F


def group_log_probs(log_probs: torch.Tensor, group_of_class: torch.Tensor, n_groups: int) -> torch.Tensor:
    return torch.stack([log_probs[:, group_of_class == g].logsumexp(-1) for g in range(n_groups)], dim=-1)


def hierarchical_ce(logits: torch.Tensor, y: torch.Tensor, group_of_class: torch.Tensor, n_groups: int,
                    log_prior: torch.Tensor | None, group_weight: float, label_smoothing: float = 0.0,
                    sample_weight: torch.Tensor | None = None) -> tuple[torch.Tensor, dict[str, float]]:
    species, group = hierarchical_ce_terms(logits, y, group_of_class, n_groups, log_prior, label_smoothing)
    loss = weighted_mean(species + group_weight * group, sample_weight)
    return loss, {"species_ce": species.mean().item(), "group_ce": group.mean().item()}


def hierarchical_ce_terms(logits: torch.Tensor, y: torch.Tensor, group_of_class: torch.Tensor, n_groups: int,
                          log_prior: torch.Tensor | None, label_smoothing: float = 0.0
                          ) -> tuple[torch.Tensor, torch.Tensor]:
    z = (logits + log_prior) if log_prior is not None else logits
    z = z.float()
    species = F.cross_entropy(z, y, label_smoothing=label_smoothing, reduction="none")
    group = F.nll_loss(group_log_probs(z.log_softmax(-1), group_of_class, n_groups), group_of_class[y],
                       reduction="none")
    return species, group


def distillation_kl_terms(student_logits: torch.Tensor, teacher_logits: torch.Tensor, temperature: float
                          ) -> torch.Tensor:
    t = temperature
    kl = F.kl_div(F.log_softmax(student_logits.float() / t, -1), F.log_softmax(teacher_logits.float() / t, -1),
                  log_target=True, reduction="none").sum(-1)
    return kl * t * t


def weighted_mean(values: torch.Tensor, weight: torch.Tensor | None) -> torch.Tensor:
    if weight is None:
        return values.mean()
    return (weight * values).sum() / weight.sum().clamp_min(1e-8)

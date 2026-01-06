"""Cost estimation utilities."""

from typing import Optional


# Known pricing (as of MVP)
BRIA_EXPAND_COST_PER_IMAGE = 0.04  # $ per output image


def estimate_expand_cost(num_images: int) -> float:
    """Estimate cost for image expansion."""
    return num_images * BRIA_EXPAND_COST_PER_IMAGE


def estimate_video_cost(num_videos: int, cost_override: Optional[float]) -> Optional[float]:
    """
    Estimate cost for video generation.
    
    Args:
        num_videos: Number of videos to generate
        cost_override: Optional manual cost per video override
        
    Returns:
        Total cost if override is set, None otherwise
    """
    if cost_override is not None and cost_override > 0:
        return num_videos * cost_override
    return None


def format_cost_estimate(
    num_images: int,
    num_videos: int,
    video_cost_override: Optional[float]
) -> str:
    """
    Format a complete cost estimate message.
    
    Returns:
        Multi-line formatted cost estimate string
    """
    expand_cost = estimate_expand_cost(num_images)
    video_cost = estimate_video_cost(num_videos, video_cost_override)
    
    lines = []
    lines.append(f"Expand cost: ${BRIA_EXPAND_COST_PER_IMAGE:.2f} × {num_images} = ${expand_cost:.2f}")
    
    if video_cost is not None:
        lines.append(f"Video cost: ${video_cost_override:.2f} × {num_videos} = ${video_cost:.2f}")
        total = expand_cost + video_cost
        lines.append(f"Total estimated cost: ${total:.2f}")
    else:
        lines.append("Video cost: unknown (time-based billing)")
        lines.append(f"Total estimated cost: ${expand_cost:.2f} + video cost (unknown)")
    
    return "\n".join(lines)


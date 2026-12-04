using System.ComponentModel.DataAnnotations;

namespace CarServiceShop.Models;

public sealed record WorksheetIntake
{
    [AllowedValues(null, "tulajdonos", "üzembentartó", "meghatalmazott")]
    public string? CustomerRole { get; init; }
    [AllowedValues(null, "Üres", "1/4", "1/2", "3/4", "Tele")]
    public string? FuelLevel { get; init; }
    [StringLength(2000)] public string? Accessories { get; init; }
    [StringLength(2000)] public string? Notes { get; init; }
    [AllowedValues(null, "nincs", "van")] public string? Damage { get; init; }
    [StringLength(2000)] public string? DamageDescription { get; init; }
    public bool? PhotosTaken { get; init; }
    [MaxLength(4)] public string[]? WorkCategories { get; init; }
    public bool? RemovedPartsRequested { get; init; }
    [StringLength(2000)] public string? CustomerMaterials { get; init; }
    public DateOnly? Deadline { get; init; }
    [Range(0, int.MaxValue)] public int? EstimatedNetCost { get; init; }
    [StringLength(2000)] public string? Observations { get; init; }
}

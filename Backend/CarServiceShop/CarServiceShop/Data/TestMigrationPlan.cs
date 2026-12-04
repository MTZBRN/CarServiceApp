using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Migrations.Operations;

namespace CarServiceShop.Data;

public static class TestMigrationPlan
{
    // Match the actual provider command as well as the compiled operation. This excludes
    // defaults, constraints, annotations producing extra SQL, rebuilds and data updates.
    public static void CheckOperation(MigrationOperation operation, IMigrationsSqlGenerator generator)
    {
        if (operation is not AddColumnOperation { IsNullable: true, Schema: null } column ||
            column.ColumnType is not ("INTEGER" or "REAL" or "TEXT" or "BLOB") ||
            column.GetAnnotations().Any() || column.DefaultValue != null || column.DefaultValueSql != null ||
            column.ComputedColumnSql != null || column.Table.StartsWith("__", StringComparison.Ordinal) ||
            !SafeIdentifier(column.Table) || !SafeIdentifier(column.Name))
            throw new InvalidOperationException("Unsupported TEST migration operation.");

        var commands = generator.Generate([operation]);
        var expected = $"ALTER TABLE \"{column.Table}\" ADD \"{column.Name}\" {column.ColumnType} NULL;";
        if (commands.Count != 1 || commands[0].CommandText.Trim() != expected)
            throw new InvalidOperationException("Unsupported TEST migration SQL.");
    }

    private static bool SafeIdentifier(string value) =>
        value.Length > 0 && value.All(c => char.IsAsciiLetterOrDigit(c) || c == '_');

    public static object Describe(string baseline)
    {
        using var db = new ApplicationDbContext(new DbContextOptionsBuilder<ApplicationDbContext>()
            .UseSqlite("Data Source=:memory:").Options);
        db.Database.OpenConnection();
        var assembly = db.GetService<IMigrationsAssembly>();
        var ids = db.Database.GetMigrations().ToArray();
        int start = Array.IndexOf(ids, baseline);
        if (start < 0 || db.Database.HasPendingModelChanges())
            throw new InvalidOperationException("Unknown baseline or unrepresented model changes.");
        foreach (var id in ids.Skip(start + 1))
        {
            var migration = assembly.CreateMigration(assembly.Migrations[id], db.Database.ProviderName!);
            if (migration.UpOperations.Count == 0) throw new InvalidOperationException("Empty TEST migration.");
            foreach (var operation in migration.UpOperations)
                CheckOperation(operation, db.GetService<IMigrationsSqlGenerator>());
        }
        db.Database.Migrate();
        using var command = db.Database.GetDbConnection().CreateCommand();
        command.CommandText = "SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name";
        using var reader = command.ExecuteReader();
        var schema = new List<string[]>();
        while (reader.Read()) schema.Add(Enumerable.Range(0, 4).Select(reader.GetString).ToArray());
        return new { migrations = ids, schema };
    }
}

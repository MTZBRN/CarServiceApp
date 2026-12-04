using CarServiceShop.Data;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Migrations.Operations;

namespace CarServiceShop.Tests;

public class TestMigrationPolicyTests
{
    [Fact]
    public void AllowsOnlyPlainNullableColumnCommands()
    {
        using var db = new ApplicationDbContext(new DbContextOptionsBuilder<ApplicationDbContext>()
            .UseSqlite("Data Source=:memory:").Options);
        var sql = db.GetService<IMigrationsSqlGenerator>();
        AddColumnOperation Column() => new() { Table = "Vehicles", Name = "Optional", ClrType = typeof(string),
                                               ColumnType = "TEXT", IsNullable = true };
        TestMigrationPlan.CheckOperation(Column(), sql);
        var required = Column(); required.IsNullable = false;
        var expression = Column(); expression.DefaultValueSql = "CURRENT_TIMESTAMP";
        foreach (var op in new MigrationOperation[] { required, expression, new DropTableOperation(),
            new SqlOperation { Sql = "SELECT 1" }, new UpdateDataOperation(), new CreateIndexOperation() })
            Assert.Throws<InvalidOperationException>(() => TestMigrationPlan.CheckOperation(op, sql));
    }

    [Fact]
    public void ActualReleaseAdmitsWorksheetIntakeAndRefusesEarlierDataMigration()
    {
        Assert.NotNull(TestMigrationPlan.Describe("20261110110646_AddWorksheetVisitAndCompanySnapshot"));
        Assert.Throws<InvalidOperationException>(() => TestMigrationPlan.Describe("20261109094536_AddWorkshopSessions"));
    }
}

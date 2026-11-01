module paper_hybrid_4to2_tb;

    reg x1, x2, x3, x4;
    reg cin;
    reg approximate;

    wire sum;
    wire carry;
    wire cout;

    paper_hybrid_4to2 uut (
        .x1(x1),
        .x2(x2),
        .x3(x3),
        .x4(x4),
        .cin(cin),
        .approximate(approximate),
        .sum(sum),
        .carry(carry),
        .cout(cout)
    );

    initial begin

        $display("Approx | X1 X2 X3 X4 Cin | Sum Carry Cout");

        approximate = 0;
        x1=0; x2=0; x3=0; x4=0; cin=0;
        #10;
        $display("   %b   | %b  %b  %b  %b   %b  |  %b    %b    %b",
                 approximate,x1,x2,x3,x4,cin,sum,carry,cout);

        approximate = 0;
        x1=1; x2=1; x3=0; x4=0; cin=0;
        #10;
        $display("   %b   | %b  %b  %b  %b   %b  |  %b    %b    %b",
                 approximate,x1,x2,x3,x4,cin,sum,carry,cout);

        approximate = 1;
        x1=0; x2=1; x3=0; x4=1; cin=0;
        #10;
        $display("   %b   | %b  %b  %b  %b   %b  |  %b    %b    %b",
                 approximate,x1,x2,x3,x4,cin,sum,carry,cout);

        approximate = 1;
        x1=1; x2=1; x3=1; x4=1; cin=1;
        #10;
        $display("   %b   | %b  %b  %b  %b   %b  |  %b    %b    %b",
                 approximate,x1,x2,x3,x4,cin,sum,carry,cout);

        $finish;
    end

endmodule
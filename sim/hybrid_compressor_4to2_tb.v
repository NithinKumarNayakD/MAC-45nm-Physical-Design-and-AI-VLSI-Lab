`timescale 1ns/1ps

module hybrid_compressor_4to2_tb;

    reg x1, x2, x3, x4, cin;
    reg approximate;

    wire sum;
    wire carry;
    wire cout;

    hybrid_compressor_4to2 uut (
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

        $display("X1 X2 X3 X4 Cin Approx | Sum Carry Cout");

        // Exact mode
        approximate = 1'b0;

        x1=0; x2=0; x3=0; x4=0; cin=0;
        #10;

        x1=0; x2=1; x3=1; x4=1; cin=0;
        #10;

        x1=1; x2=1; x3=1; x4=1; cin=1;
        #10;

        // Approximate mode
        approximate = 1'b1;

        x1=0; x2=0; x3=0; x4=0; cin=0;
        #10;

        x1=0; x2=1; x3=1; x4=1; cin=0;
        #10;

        x1=1; x2=1; x3=1; x4=1; cin=1;
        #10;

        $finish;

    end

    always @(*) begin
        $display("%b  %b  %b  %b  %b    %b     |   %b    %b     %b",
                 x1,x2,x3,x4,cin,
                 approximate,
                 sum,carry,cout);
    end

endmodule
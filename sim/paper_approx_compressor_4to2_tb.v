module paper_approx_compressor_4to2_tb;

    reg x1, x2, x3, x4;
    wire sum, carry;

    paper_approx_compressor_4to2 uut (
        .x1(x1),
        .x2(x2),
        .x3(x3),
        .x4(x4),
        .sum(sum),
        .carry(carry)
    );

    initial begin

        $display("X1 X2 X3 X4 | Sum Carry");

        x1=0; x2=0; x3=0; x4=0; #10;
        $display("%b  %b  %b  %b  |  %b    %b",
                 x1,x2,x3,x4,sum,carry);

        x1=0; x2=0; x3=0; x4=1; #10;
        $display("%b  %b  %b  %b  |  %b    %b",
                 x1,x2,x3,x4,sum,carry);

        x1=0; x2=1; x3=0; x4=1; #10;
        $display("%b  %b  %b  %b  |  %b    %b",
                 x1,x2,x3,x4,sum,carry);

        x1=1; x2=1; x3=0; x4=0; #10;
        $display("%b  %b  %b  %b  |  %b    %b",
                 x1,x2,x3,x4,sum,carry);

        x1=1; x2=1; x3=1; x4=1; #10;
        $display("%b  %b  %b  %b  |  %b    %b",
                 x1,x2,x3,x4,sum,carry);

        $finish;
    end

endmodule